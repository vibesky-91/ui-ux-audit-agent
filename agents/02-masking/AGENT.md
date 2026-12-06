# Agent 02: Masking (code, no model)

**Job.** Cover personal data on every screen before any model sees it.

**How.** Local text recognition (RapidOCR, on this computer) reads each text box, then these rules add grey boxes labelled "masked":
- **phone:** a run of 10 or more digits (not a time or a date), a partly hidden number, or the value next to "Mobile", "Phone", "sent to" and similar labels. When a label and a number are read as one box, only the number is covered.
- **names:** any text containing a name from `config/private_names.txt`.
- **otp:** on a screen that mentions an OTP or a code, the whole row of digits under the label, even when single digits were not read.
- **payment_ids:** the value next to "Payment ID", "Order ID", "Transaction ID", "UPI ID", "UTR", "Reference", and any payment handle on its own shaped like name@bank (for example a UPI ID).
- **email:** text shaped like an email address.

**Writes.** `runs/<run>/frames/<frame>.png` (masked only) and the mask boxes in `frames.json`. The unmasked frame is never written to disk.

**Settings.** `config/prepare.json` → `mask` turns each kind on or off; `config/private_names.txt` lists the names.

**Known limit.** Text recognition misses some text (stylised fonts, text over images, names in other scripts). Agent 03 checks for what was missed.
