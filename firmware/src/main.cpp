#include "qcrt/fsm.hpp"
#include "qcrt/types.hpp"

#ifdef ARDUINO
#include <Arduino.h>
#include "myosa_hal.hpp"

static qcrt::MyosaHal g_hal;
static qcrt::TrialFsm g_fsm;

void setup() {
    Serial.begin(115200);
    qcrt::Config cfg{};
    g_hal.begin(cfg);
    g_fsm.init(cfg, &g_hal);
    Serial.println(qcrt::MANDATORY_DISCLAIMER);
}

void loop() {
    g_fsm.step();
    delay(1);
}

#else
#include <cstdio>
#include "sim_hal.hpp"

int main() {
    qcrt::Config cfg{};
    qcrt::SimHal sim;
    sim.configure_scenario(1.8f, 4.2f, 5.0f, false);

    qcrt::TrialFsm fsm;
    fsm.init(cfg, &sim);
    sim.trigger_button();

    for (int tick = 0; tick < 1000; ++tick) {
        fsm.step();
        if (fsm.state() == qcrt::FsmState::RESULT) {
            break;
        }
        sim.advance_to_next_tick();
    }

    const auto& r = fsm.last_result();
    std::printf("State=%s Passed=%d Primary=%s t90_optical=%.3fs fit_CI=[%.3f, %.3f] OLED_in_RECORD=%d\n",
        qcrt::state_name(fsm.state()),
        r.passed ? 1 : 0,
        qcrt::channel_name(r.primary_channel),
        r.t90_optical_s,
        r.fit_ci_low_s,
        r.fit_ci_high_s,
        sim.oled_written_during_record() ? 1 : 0);
    std::printf("%s\n", qcrt::MANDATORY_DISCLAIMER);
    return (r.passed && !sim.oled_written_during_record()) ? 0 : 1;
}
#endif
