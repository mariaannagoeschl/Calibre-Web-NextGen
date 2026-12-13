### Fixed

- **A Kobo keeps the covers of books it hasn't downloaded yet.** Since v4.1.44 every Kobo cover was sent with `Cache-Control: private, no-store`, so the Kobo was not allowed to keep it. Covers of books still showing "Download" appeared while Wi-Fi was on, disappeared again on another page or after the next sync, and only downloaded books kept theirs. A cover requested by its current cover id is now sent as private and long-lived; any other Kobo cover may still be stored and is checked again.
