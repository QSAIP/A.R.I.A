//! PCM16 WAV utilities. Samples are interleaved before conversion to mono.
use std::{fs, path::Path};

#[derive(Clone, Debug)]
pub struct Audio {
    pub samples: Vec<f32>,
    pub sample_rate: u32,
}

impl Audio {
    pub fn new(samples: Vec<f32>, sample_rate: u32) -> Result<Self, String> {
        if sample_rate == 0 || samples.iter().any(|x| !x.is_finite() || x.abs() > 1.0) {
            return Err("invalid sample rate or samples outside [-1, 1]".into());
        }
        Ok(Self {
            samples,
            sample_rate,
        })
    }

    pub fn resample(&self, rate: u32) -> Result<Self, String> {
        if rate == 0 || self.sample_rate == 0 {
            return Err("invalid sample rate".into());
        }
        if rate == self.sample_rate {
            return Ok(self.clone());
        }
        let length =
            (self.samples.len() as u128 * rate as u128 / self.sample_rate as u128) as usize;
        if length > 100_000_000 {
            return Err("resampled audio too large".into());
        }
        let samples = (0..length)
            .map(|i| {
                let pos = i as f64 * self.sample_rate as f64 / rate as f64;
                let a = (pos as usize).min(self.samples.len().saturating_sub(1));
                let b = (a + 1).min(self.samples.len().saturating_sub(1));
                self.samples[a] + (self.samples[b] - self.samples[a]) * pos.fract() as f32
            })
            .collect();
        Self::new(samples, rate)
    }
}

pub fn read_wav(path: impl AsRef<Path>) -> Result<Audio, String> {
    let b = fs::read(path).map_err(|e| e.to_string())?;
    if b.len() < 12 || &b[..4] != b"RIFF" || &b[8..12] != b"WAVE" {
        return Err("expected RIFF WAV".into());
    }
    let mut pos = 12usize;
    let mut format = None;
    let mut data = None;
    while pos + 8 <= b.len() {
        let n = u32::from_le_bytes(b[pos + 4..pos + 8].try_into().unwrap()) as usize;
        let start = pos + 8;
        let end = start.checked_add(n).ok_or("invalid WAV chunk")?;
        if end > b.len() {
            return Err("truncated WAV chunk".into());
        }
        match &b[pos..pos + 4] {
            b"fmt " if n >= 16 => {
                let f = u16::from_le_bytes(b[start..start + 2].try_into().unwrap());
                let channels = u16::from_le_bytes(b[start + 2..start + 4].try_into().unwrap());
                let rate = u32::from_le_bytes(b[start + 4..start + 8].try_into().unwrap());
                let bits = u16::from_le_bytes(b[start + 14..start + 16].try_into().unwrap());
                format = Some((f, channels, rate, bits));
            }
            b"data" => data = Some(&b[start..end]),
            _ => {}
        }
        pos = end + (n & 1);
    }
    let (f, channels, rate, bits) = format.ok_or("missing WAV format")?;
    if f != 1 || bits != 16 || channels == 0 || rate == 0 {
        return Err("only PCM16 WAV is supported".into());
    }
    let data = data.ok_or("missing WAV data")?;
    let frame = channels as usize * 2;
    if data.len() % frame != 0 {
        return Err("incomplete WAV frame".into());
    }
    let samples = data
        .chunks_exact(frame)
        .map(|c| {
            c.chunks_exact(2)
                .map(|v| i16::from_le_bytes([v[0], v[1]]) as f32 / 32768.0)
                .sum::<f32>()
                / channels as f32
        })
        .collect();
    Audio::new(samples, rate)
}

pub fn write_wav(path: impl AsRef<Path>, audio: &Audio) -> Result<(), String> {
    Audio::new(audio.samples.clone(), audio.sample_rate)?;
    let len = audio
        .samples
        .len()
        .checked_mul(2)
        .and_then(|n| u32::try_from(n).ok())
        .ok_or("audio too large")?;
    let total = len.checked_add(36).ok_or("audio too large")?;
    let byte_rate = audio.sample_rate.checked_mul(2).ok_or("invalid rate")?;
    let mut b = Vec::new();
    b.extend(b"RIFF");
    b.extend(total.to_le_bytes());
    b.extend(b"WAVEfmt ");
    b.extend(16u32.to_le_bytes());
    b.extend(1u16.to_le_bytes());
    b.extend(1u16.to_le_bytes());
    b.extend(audio.sample_rate.to_le_bytes());
    b.extend(byte_rate.to_le_bytes());
    b.extend(2u16.to_le_bytes());
    b.extend(16u16.to_le_bytes());
    b.extend(b"data");
    b.extend(len.to_le_bytes());
    for x in &audio.samples {
        b.extend(((*x * 32768.0).round().clamp(-32768.0, 32767.0) as i16).to_le_bytes());
    }
    fs::write(path, b).map_err(|e| e.to_string())
}

/// Simple energy-based speech candidate regions, in seconds.
pub fn energy_vad(audio: &Audio, threshold: f32, frame_ms: u32) -> Result<Vec<(f64, f64)>, String> {
    if audio.sample_rate == 0 || !threshold.is_finite() || threshold < 0.0 || frame_ms == 0 {
        return Err("invalid VAD settings".into());
    }
    let frame = ((audio.sample_rate as u64 * frame_ms as u64 / 1000) as usize).max(1);
    let mut regions = Vec::new();
    let mut start = None;
    for (i, chunk) in audio.samples.chunks(frame).enumerate() {
        let rms = (chunk.iter().map(|x| x * x).sum::<f32>() / chunk.len() as f32).sqrt();
        let t = (i * frame) as f64 / audio.sample_rate as f64;
        if rms >= threshold {
            start.get_or_insert(t);
        } else if let Some(s) = start.take() {
            regions.push((s, t));
        }
    }
    if let Some(s) = start {
        regions.push((s, audio.samples.len() as f64 / audio.sample_rate as f64));
    }
    Ok(regions)
}
