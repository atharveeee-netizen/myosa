#include "qcrt/types.hpp"

namespace qcrt {

const char* state_name(FsmState s) {
    switch (s) {
        case FsmState::IDLE: return "IDLE";
        case FsmState::BASELINE: return "BASELINE";
        case FsmState::PRESS: return "PRESS";
        case FsmState::HOLD: return "HOLD";
        case FsmState::RELEASE: return "RELEASE";
        case FsmState::RECORD: return "RECORD";
        case FsmState::ANALYSE: return "ANALYSE";
        case FsmState::RESULT: return "RESULT";
        default: return "UNKNOWN";
    }
}

const char* gate_name(uint8_t gate_index) {
    switch (gate_index) {
        case 1: return "G1";
        case 2: return "G2";
        case 3: return "G3";
        case 4: return "G4";
        case 5: return "G5";
        case 6: return "G6";
        case 7: return "G7";
        case 8: return "G8";
        case 9: return "G9";
        default: return "NONE";
    }
}

const char* channel_name(ChannelId ch) {
    switch (ch) {
        case ChannelId::R: return "R";
        case ChannelId::G: return "G";
        case ChannelId::B: return "B";
        case ChannelId::C: return "C";
        default: return "NONE";
    }
}

const char* quality_label_name(QualityLabel q) {
    switch (q) {
        case QualityLabel::GOOD: return "Good";
        case QualityLabel::FAIR: return "Fair";
        case QualityLabel::REJECTED:
        default:
            return "Rejected";
    }
}

uint8_t first_failed_gate(uint16_t mask) {
    for (uint8_t i = 0; i < 9; ++i) {
        if ((mask & static_cast<uint16_t>(1u << i)) != 0u) {
            return static_cast<uint8_t>(i + 1u);
        }
    }
    return 0;
}

}  // namespace qcrt
