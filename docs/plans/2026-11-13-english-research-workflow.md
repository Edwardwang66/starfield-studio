# English application and proposal-aligned experiments

The most recently uploaded proposal PDF describes noise, sky gradients and mild defocus, with Canon supervision for training and phone-only inference. The open LaTeX source describes an earlier, different on-device project. A clarification is pending; retain the uploaded PDF workflow unless the user selects the LaTeX version. Do not edit the proposal document.

- Translate Mac UI, iOS UI, accessibility text, permission explanations and backend device messages into English. Keep stored user content and stable schema identifiers unchanged.
- Make the implemented research comparisons explicit: background surface controls, inverse-variance mean versus robust sigma-clipped fusion, and no-deblur versus background-aware RL with a declared PSF.
- Freeze geometry and sky across the noise comparison. Use bounded-memory tiles with disk-backed prepared frames, and report sample rejection, shared support and runtime. Single-frame inputs cannot produce a multi-frame noise comparison.
- Expose P0/P1/P2/P3 readiness without pretending absent learned models or calibration are implemented. Preserve separate Canon training targets and independent evaluation references.
- Provide a benchmark preparation report for native Night mode, C1, C2 and independent references. Missing time, reference catalog or calibration stays unknown, never a parity pass.
- Validate numerical behavior and API output, scan runtime copy for untranslated strings, run existing desktop tests and macOS/iOS CI, and independently review changes before publishing.
