use crate::{Engine, Request};
use serde_json::json;
use std::{
    ffi::{c_char, CStr, CString},
    panic::{catch_unwind, AssertUnwindSafe},
    sync::Mutex,
};

pub struct AriaHandle(Mutex<Engine>);

#[no_mangle]
pub extern "C" fn aria_create() -> *mut AriaHandle {
    catch_unwind(|| Box::into_raw(Box::new(AriaHandle(Mutex::new(Engine::new())))))
        .unwrap_or(std::ptr::null_mut())
}

/// Create an engine with an explicit worker script path (UTF-8).
#[no_mangle]
pub unsafe extern "C" fn aria_create_with_worker(path: *const c_char) -> *mut AriaHandle {
    catch_unwind(AssertUnwindSafe(|| {
        if path.is_null() {
            return std::ptr::null_mut();
        }
        let Ok(path) = CStr::from_ptr(path).to_str() else {
            return std::ptr::null_mut();
        };
        let engine = Engine::with_worker(std::path::PathBuf::from(path));
        Box::into_raw(Box::new(AriaHandle(Mutex::new(engine))))
    }))
    .unwrap_or(std::ptr::null_mut())
}

/// The returned UTF-8 JSON string must be released with aria_string_free.
/// Caller must keep handle and input valid for the duration of this call.
#[no_mangle]
pub unsafe extern "C" fn aria_call(handle: *mut AriaHandle, request: *const c_char) -> *mut c_char {
    let result = catch_unwind(AssertUnwindSafe(|| -> Result<serde_json::Value, String> {
        let handle = handle.as_ref().ok_or("null handle")?;
        if request.is_null() {
            return Err("null request".into());
        }
        let text = CStr::from_ptr(request)
            .to_str()
            .map_err(|e| e.to_string())?;
        let req: Request = serde_json::from_str(text).map_err(|e| e.to_string())?;
        handle
            .0
            .lock()
            .map_err(|_| "engine lock poisoned")?
            .infer(req)
    }));
    let response = match result {
        Ok(Ok(value)) => json!({"result": value}),
        Ok(Err(error)) => json!({"error": error}),
        Err(_) => json!({"error": "internal panic"}),
    };
    CString::new(response.to_string()).unwrap().into_raw()
}

#[no_mangle]
pub unsafe extern "C" fn aria_string_free(value: *mut c_char) {
    if !value.is_null() {
        drop(CString::from_raw(value));
    }
}

/// No calls may be in flight when the handle is destroyed.
#[no_mangle]
pub unsafe extern "C" fn aria_destroy(handle: *mut AriaHandle) {
    if !handle.is_null() {
        drop(Box::from_raw(handle));
    }
}
