#pragma once
#include <aria/aria.h>
#include <memory>
#include <stdexcept>
#include <string>

namespace aria {
class Engine {
    struct Deleter { void operator()(AriaHandle* p) const { aria_destroy(p); } };
    std::unique_ptr<AriaHandle, Deleter> handle_;
public:
    Engine() : handle_(aria_create()) {
        if (!handle_) throw std::runtime_error("aria_create failed");
    }
    // Returns the JSON envelope, including any error field.
    std::string call(const std::string& request) {
        char* p = aria_call(handle_.get(), request.c_str());
        if (!p) throw std::runtime_error("aria_call failed");
        std::unique_ptr<char, decltype(&aria_string_free)> owned(p, aria_string_free);
        return std::string(owned.get());
    }
};
}
