### Fixed

- **A Kobo is told to send reading progress to your server.** The address list a Kobo gets at the start of a sync named your server for the library sync, but still named the Kobo Store for reading progress. A Kobo that uses those addresses as given could sync books while its reading progress never arrived. Reading progress now uses the same server address as the library sync.
