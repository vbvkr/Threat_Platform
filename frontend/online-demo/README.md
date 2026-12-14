# Online demonstration

GitHub Pages serves static files only, so the public site runs without the API and the database. It answers requests from a recording.

| File | Purpose |
| --- | --- |
| `record.mjs` | Reads the running API and writes `recording.json.gz` |
| `recording.json.gz` | Recorded answers and the list of records that get a page |
| `build.mjs` | Builds the static site into `frontend/out` |
| `../src/lib/online-demo.ts` | Answers requests from the recording, with filters, sorting and pages |

`.github/workflows/pages.yml` builds and publishes the site after every change of `frontend` on `main`.

To renew the recording, start the platform, then run `node online-demo/record.mjs` in `frontend` (Node.js 22.18 or newer) and commit the result.
The recording becomes public: only record data that everyone may see. Names and addresses of the network adapters are never recorded.
