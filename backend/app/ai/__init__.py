"""AI processing (STEP 08-10).

onnxruntime (used by faster-whisper's VAD) ships Microsoft 1DS telemetry that, once imported,
resolves and connects to a Microsoft endpoint over HTTPS. AI runs on user media and must not
talk to the network, so it is switched off here, before any AI module can import onnxruntime
(the library reads this variable when it loads; calling its disable function afterwards was
measured not to stop the connection). Child processes inherit it.
"""

import os

os.environ["ORT_DISABLE_TELEMETRY"] = "1"
