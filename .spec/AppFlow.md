# Application Flow (.spec/AppFlow.md)

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> BASELINE : Start Button / BLE START
    BASELINE --> PRESS : Dark frames + preload check
    PRESS --> HOLD : Force in [3.0, 5.0] N band
    HOLD --> RELEASE : Hold duration >= T_hold
    RELEASE --> RECORD : Pressure drop < 0.5 * P_hold
    RECORD --> ANALYSE : Record window (10 s) + post dark frames
    ANALYSE --> RESULT : G1-G9 eval, GN fit, 200x bootstrap CI
    RESULT --> IDLE : Acknowledge / Next trial
    BASELINE --> IDLE : ABORT
    PRESS --> IDLE : ABORT
    HOLD --> IDLE : ABORT
    RELEASE --> IDLE : ABORT
    RECORD --> IDLE : ABORT
    ANALYSE --> IDLE : ABORT
```

## Trial Lifecycle
1. **IDLE -> BASELINE:** Capture LED-off dark frames (`G5`), re-zero ambient pressure `P_amb` (`F7`), verify preload `<= 7.0 hPa` (`F6`).
2. **PRESS -> HOLD:** Operator presses into `3.0-5.0 N` band (`G1`); timer counts `5.0 s` (`5-10 s` configurable) with live OLED bar (`G2`).
3. **RELEASE -> RECORD:** Detect coarse `t0` (`Eq. 2`), refine with optical inflection, validate release speed `<= 0.3 s` (`G3`), silence OLED, sample `36 Hz` RGBC for `10 s`, capture trailing dark frames.
4. **ANALYSE -> RESULT:** Check motion (`G4`), clipping (`G6`), contrast (`G7`), fit (`G8`), optional `G9`. Pick `primary_channel`, compute residual and moving-block `fit CI`, emit result with mandatory disclaimer.
