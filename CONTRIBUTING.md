# Contributing

1. Keep user documents, OCR output, databases, logs, model weights, and local
   runtimes out of commits.
2. Pin any change to MinerU or DocVortex against the exact versions in
   `requirements.lock.txt`.
3. Regenerate patches after modifying site-package code and verify them against
   clean upstream wheels.
4. Add a regression test for task recovery, result restoration, and PDF layout
   changes.
5. Keep both HTTP services bound to `127.0.0.1` by default.
