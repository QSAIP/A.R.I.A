// Package aria wraps the A.R.I.A C ABI. Build the Rust shared library first.
package aria

/*
#cgo CFLAGS: -I${SRCDIR}/../../../include
#cgo LDFLAGS: -L${SRCDIR}/../../../target/release -laria
#include <stdlib.h>
#include <aria/aria.h>
*/
import "C"
import (
	"encoding/json"
	"errors"
	"unsafe"
)

type Engine struct{ handle *C.AriaHandle }

func New() (*Engine, error) {
	h := C.aria_create()
	if h == nil {
		return nil, errors.New("aria_create failed")
	}
	return &Engine{handle: h}, nil
}

// Call accepts a request object and returns the result object.
func (e *Engine) Call(request map[string]interface{}) (json.RawMessage, error) {
	if e.handle == nil {
		return nil, errors.New("engine closed")
	}
	b, err := json.Marshal(request)
	if err != nil {
		return nil, err
	}
	input := C.CString(string(b))
	defer C.free(unsafe.Pointer(input))
	out := C.aria_call(e.handle, input)
	if out == nil {
		return nil, errors.New("aria_call failed")
	}
	defer C.aria_string_free(out)
	var response struct {
		Result json.RawMessage `json:"result"`
		Error  string          `json:"error"`
	}
	if err = json.Unmarshal([]byte(C.GoString(out)), &response); err != nil {
		return nil, err
	}
	if response.Error != "" {
		return nil, errors.New(response.Error)
	}
	return response.Result, nil
}

// Close must not race with Call.
func (e *Engine) Close() {
	if e.handle != nil {
		C.aria_destroy(e.handle)
		e.handle = nil
	}
}
