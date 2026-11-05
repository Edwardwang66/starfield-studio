# Dual USB connection option

User request: retain wireless operation and add a mode where Canon and iPhone each connect to the Mac by cable.

Use Apple's USB Personal Hotspot network for iPhone, with the existing authenticated HTTP uploader and durable queue. Canon keeps gphoto2 / EOS Utility USB acquisition. This requires Personal Hotspot availability; plain cable attachment does not expose an application upload endpoint. No usbmux reverse forwarding or direct filesystem polling is claimed.

Implementation: (1) tested, bounded read-only macOS USB-network discovery; (2) authenticated discovery endpoint; (3) desktop pairing mode selector, candidate selection and explicit disconnected/error states; (4) iPhone connection-mode hints; (5) field instructions and tests, then publish to the existing private repository.

Never guess a static 172.20.10.x address or label a detected interface as a verified transfer. Verify the actual cable path in the field with Wi-Fi disabled. Persist original capture destinations when changing UI hints; use existing queue-retarget recovery for pending frames.
