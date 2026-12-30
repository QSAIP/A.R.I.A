pub mod audio;
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::{
    collections::HashMap,
    io::{BufRead, BufReader, Write},
    path::PathBuf,
    process::{Child, ChildStdin, ChildStdout, Command, Stdio},
};

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(default)]
pub struct Request {
    pub op: String,
    pub backend: String,
    pub audio_path: Option<String>,
    pub output_path: Option<String>,
    pub text: Option<String>,
    pub language: Option<String>,
    pub voice: Option<String>,
    pub samples: Option<Vec<f32>>,
    pub sample_rate: Option<u32>,
    pub options: Value,
}
impl Default for Request {
    fn default() -> Self {
        Self {
            op: String::new(),
            backend: String::new(),
            audio_path: None,
            output_path: None,
            text: None,
            language: None,
            voice: None,
            samples: None,
            sample_rate: None,
            options: json!({}),
        }
    }
}
impl Request {
    pub fn audio(&self) -> Result<audio::Audio, String> {
        if let Some(s) = &self.samples {
            audio::Audio::new(s.clone(), self.sample_rate.ok_or("sample_rate required")?)
        } else {
            audio::read_wav(
                self.audio_path
                    .as_ref()
                    .ok_or("audio_path or samples required")?,
            )
        }
    }
}

/// Implement this trait to register an in-process model adapter.
pub trait Backend: Send {
    fn infer(&mut self, request: &Request) -> Result<Value, String>;
}

struct Worker {
    child: Child,
    input: ChildStdin,
    output: BufReader<ChildStdout>,
}
impl Worker {
    fn start(path: &PathBuf) -> Result<Self, String> {
        let python = std::env::var("ARIA_PYTHON").unwrap_or_else(|_| "python3".into());
        let mut child = Command::new(python)
            .arg("-u")
            .arg(path)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::inherit())
            .spawn()
            .map_err(|e| format!("start worker: {e}"))?;
        let input = child.stdin.take().ok_or("worker stdin unavailable")?;
        let output = BufReader::new(child.stdout.take().ok_or("worker stdout unavailable")?);
        Ok(Self {
            child,
            input,
            output,
        })
    }
    fn call(&mut self, request: &Request) -> Result<Value, String> {
        serde_json::to_writer(&mut self.input, request).map_err(|e| e.to_string())?;
        self.input
            .write_all(b"\n")
            .and_then(|_| self.input.flush())
            .map_err(|e| e.to_string())?;
        let mut line = String::new();
        if self
            .output
            .read_line(&mut line)
            .map_err(|e| e.to_string())?
            == 0
        {
            return Err("worker exited; recreate the engine to restart it".into());
        }
        let response: Value =
            serde_json::from_str(&line).map_err(|e| format!("invalid worker response: {e}"))?;
        if let Some(error) = response.get("error") {
            return Err(error.as_str().unwrap_or("worker error").into());
        }
        response
            .get("result")
            .cloned()
            .ok_or("missing worker result".into())
    }
}
impl Drop for Worker {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

struct Stream {
    request: Request,
    samples: Vec<f32>,
    rate: u32,
    last_partial: usize,
    native: bool,
}

pub struct Engine {
    backends: HashMap<String, Box<dyn Backend>>,
    worker: Option<Worker>,
    worker_path: PathBuf,
    streams: HashMap<u64, Stream>,
    next_id: u64,
}
impl Default for Engine {
    fn default() -> Self {
        Self::new()
    }
}
impl Engine {
    pub fn new() -> Self {
        let path = std::env::var_os("ARIA_WORKER")
            .map(PathBuf::from)
            .unwrap_or_else(|| {
                PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../workers/worker.py")
            });
        Self::with_worker(path)
    }
    pub fn with_worker(path: PathBuf) -> Self {
        Self {
            backends: HashMap::new(),
            worker: None,
            worker_path: path,
            streams: HashMap::new(),
            next_id: 1,
        }
    }
    pub fn register(&mut self, name: impl Into<String>, backend: Box<dyn Backend>) {
        self.backends.insert(name.into(), backend);
    }
    fn worker_call(&mut self, r: &Request) -> Result<Value, String> {
        if self.worker.is_none() {
            self.worker = Some(Worker::start(&self.worker_path)?);
        }
        self.worker.as_mut().unwrap().call(r)
    }
    pub fn infer(&mut self, r: Request) -> Result<Value, String> {
        match r.op.as_str() {
            "audio_info" => {
                let a = r.audio()?;
                Ok(
                    json!({"sample_rate": a.sample_rate, "samples": a.samples.len(),
                    "duration": a.samples.len() as f64 / a.sample_rate as f64}),
                )
            }
            "audio_convert" => {
                let a = r.audio()?.resample(r.sample_rate.unwrap_or(16000))?;
                let path = r.output_path.as_ref().ok_or("output_path required")?;
                audio::write_wav(path, &a)?;
                Ok(json!({"output_path": path, "sample_rate": a.sample_rate}))
            }
            "vad" if r.backend == "energy" || r.backend.is_empty() => {
                let a = r.audio()?;
                let threshold = r.options["threshold"].as_f64().unwrap_or(0.02) as f32;
                let frame = r.options["frame_ms"].as_u64().unwrap_or(30);
                let frame = u32::try_from(frame).map_err(|_| "frame_ms too large")?;
                let regions = audio::energy_vad(&a, threshold, frame)?;
                Ok(
                    json!({"regions": regions.iter().map(|(s,e)| json!({"start":s,"end":e})).collect::<Vec<_>>()}),
                )
            }
            "speech_translate" => {
                let stt = r.options["stt_backend"]
                    .as_str()
                    .ok_or("options.stt_backend required")?;
                let translation = r.options["translation"]
                    .as_object()
                    .ok_or("options.translation required")?;
                let mut transcribe = r.clone();
                transcribe.op = "transcribe".into();
                transcribe.backend = stt.into();
                transcribe.options = r.options.get("stt_options").cloned().unwrap_or(json!({}));
                let transcript = self.infer(transcribe)?;
                let text = transcript["text"]
                    .as_str()
                    .ok_or("STT backend did not return text")?;
                let backend = r.options["translation_backend"]
                    .as_str()
                    .unwrap_or("transformers");
                let translated = self.infer(Request {
                    op: "translate".into(),
                    backend: backend.into(),
                    text: Some(text.into()),
                    options: Value::Object(translation.clone()),
                    ..Request::default()
                })?;
                Ok(json!({"transcript": transcript, "translation": translated}))
            }
            "stream_open" => {
                let rate = r.sample_rate.ok_or("sample_rate required")?;
                if rate == 0 {
                    return Err("invalid sample rate".into());
                }
                let id = self.next_id;
                self.next_id = self.next_id.checked_add(1).ok_or("stream ID exhausted")?;
                let native = r.backend == "tinyasr" && !self.backends.contains_key("tinyasr");
                if native {
                    if rate != 16000 {
                        return Err("native TinyASR streaming requires 16000 Hz".into());
                    }
                    let mut open = r.clone();
                    if !open.options.is_object() {
                        open.options = json!({});
                    }
                    open.options["stream_id"] = json!(id);
                    self.worker_call(&open)?;
                }
                let mut request = r;
                request.op = "transcribe".into();
                self.streams.insert(
                    id,
                    Stream {
                        request,
                        samples: Vec::new(),
                        rate,
                        last_partial: 0,
                        native,
                    },
                );
                Ok(json!({"stream_id": id}))
            }
            "stream_push" | "stream_finish" | "stream_close" => {
                let id = r.options["stream_id"]
                    .as_u64()
                    .ok_or("options.stream_id required")?;
                let native = self.streams.get(&id).ok_or("unknown stream")?.native;
                if native {
                    if r.op == "stream_push" {
                        let samples = r.samples.as_ref().ok_or("samples required")?;
                        audio::Audio::new(samples.clone(), 16000)?;
                        if r.sample_rate.is_some_and(|rate| rate != 16000) {
                            return Err("sample rate changed".into());
                        }
                    }
                    let mut call = r;
                    call.backend = "tinyasr".into();
                    call.options = json!({"stream_id": id});
                    if call.op != "stream_push" {
                        self.streams.remove(&id);
                    }
                    return self.worker_call(&call);
                }
                if r.op == "stream_close" {
                    self.streams.remove(&id).ok_or("unknown stream")?;
                    return Ok(json!({"closed": true}));
                }
                if r.op == "stream_push" {
                    let stream = self.streams.get_mut(&id).ok_or("unknown stream")?;
                    if r.sample_rate.is_some_and(|rate| rate != stream.rate) {
                        return Err("sample rate changed".into());
                    }
                    let samples = r.samples.ok_or("samples required")?;
                    audio::Audio::new(samples.clone(), stream.rate)?;
                    if stream.samples.len().saturating_add(samples.len()) > 10_000_000 {
                        return Err("stream buffer limit exceeded".into());
                    }
                    stream.samples.extend(samples);
                    let count = stream.samples.len();
                    // Optional incremental snapshots re-run the backend on buffered audio.
                    let interval = stream.request.options["partial_interval_ms"]
                        .as_u64()
                        .unwrap_or(0);
                    let due = interval > 0
                        && (count - stream.last_partial) as u128 * 1000
                            >= interval as u128 * stream.rate as u128;
                    if due {
                        stream.last_partial = count;
                        let mut req = stream.request.clone();
                        req.samples = Some(stream.samples.clone());
                        req.sample_rate = Some(stream.rate);
                        req.audio_path = None;
                        let partial = self.infer(req)?;
                        return Ok(json!({"buffered_samples": count, "partial": partial}));
                    }
                    return Ok(json!({"buffered_samples": count}));
                }
                let stream = self.streams.remove(&id).ok_or("unknown stream")?;
                let mut req = stream.request;
                req.samples = Some(stream.samples);
                req.sample_rate = Some(stream.rate);
                req.audio_path = None;
                self.infer(req)
            }
            _ => {
                if r.backend.is_empty() {
                    return Err("backend required for model inference".into());
                }
                if let Some(backend) = self.backends.get_mut(&r.backend) {
                    return backend.infer(&r);
                }
                self.worker_call(&r)
            }
        }
    }
}

mod ffi;

#[cfg(test)]
mod tests {
    use super::*;
    struct Fake;
    impl Backend for Fake {
        fn infer(&mut self, r: &Request) -> Result<Value, String> {
            Ok(
                json!({"text": r.text.clone().unwrap_or_else(|| "hello".into()),
                "count": r.samples.as_ref().map(Vec::len).unwrap_or(0)}),
            )
        }
    }
    #[test]
    fn switchable_backends_and_translation() {
        let mut engine = Engine::new();
        engine.register("first", Box::new(Fake));
        engine.register("second", Box::new(Fake));
        let result = engine
            .infer(
                serde_json::from_value(json!({
                    "op":"speech_translate", "options":{"stt_backend":"first",
                    "translation_backend":"second","translation":{}}
                }))
                .unwrap(),
            )
            .unwrap();
        assert_eq!(result["translation"]["text"], "hello");
    }
    #[test]
    fn streaming_snapshots_and_close() {
        let mut engine = Engine::new();
        engine.register("fake", Box::new(Fake));
        let open = engine
            .infer(
                serde_json::from_value(json!({
                    "op":"stream_open","backend":"fake","sample_rate":1000,
                    "options":{"partial_interval_ms":2}
                }))
                .unwrap(),
            )
            .unwrap();
        let id = open["stream_id"].as_u64().unwrap();
        let push = engine
            .infer(
                serde_json::from_value(json!({
                    "op":"stream_push","samples":[0.0,0.2],"options":{"stream_id":id}
                }))
                .unwrap(),
            )
            .unwrap();
        assert_eq!(push["partial"]["count"], 2);
        let done = engine
            .infer(
                serde_json::from_value(json!({
                    "op":"stream_finish","options":{"stream_id":id}
                }))
                .unwrap(),
            )
            .unwrap();
        assert_eq!(done["count"], 2);
        assert!(engine
            .infer(
                serde_json::from_value(json!({
                    "op":"stream_finish","options":{"stream_id":id}
                }))
                .unwrap()
            )
            .is_err());
    }
    #[test]
    fn audio_vad_and_resampling() {
        let a = audio::Audio::new(vec![0.0, 0.0, 0.5, 0.5], 1000).unwrap();
        let regions = audio::energy_vad(&a, 0.1, 2).unwrap();
        assert_eq!(regions, vec![(0.002, 0.004)]);
        assert_eq!(a.resample(2000).unwrap().samples.len(), 8);
        assert!(audio::Audio::new(vec![f32::NAN], 1000).is_err());
    }
    #[test]
    fn wav_roundtrip() {
        let path = std::env::temp_dir().join(format!("aria-test-{}.wav", std::process::id()));
        let a = audio::Audio::new(vec![-1.0, 0.0, 0.5], 16000).unwrap();
        audio::write_wav(&path, &a).unwrap();
        let b = audio::read_wav(&path).unwrap();
        std::fs::remove_file(path).unwrap();
        assert_eq!(a.samples, b.samples);
    }
}
