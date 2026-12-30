#include <aria/engine.hpp>
#include <iostream>
int main() {
    aria::Engine engine;
    std::cout << engine.call(R"({"op":"audio_info","samples":[0,0.5],"sample_rate":2})") << '\n';
}
