# ComputeCarbon privacy

## Browser extension (v0.2)
- **Runs only on** chatgpt.com, chat.openai.com, claude.ai and chat.ai.duke.edu (DukeGPT). It reads the visible conversation on those pages to count words and tokens. It does not read cookies, login tokens, network traffic or any private API.
- **Stores** one record per AI answer it saw finish, in the browser's IndexedDB on your device: time, site, model (or "assumed"), task type (from a local keyword rule), token counts, the electricity/carbon/water estimates, regenerate/stopped flags, a short one-way hash of the conversation id, and the calculation and data versions.
- **Never stores** what you wrote or what the AI answered. For ChatGPT, the visible text is passed inside the extension to OpenAI's open-source tokenizer to count tokens, then discarded.
- **Pre-send tip (optional, on by default)**: while you type, the extension reads the draft in the message box on that page, checks it against local keyword rules (for example "email" or "summarize") and may show a tip. The draft is not stored, logged or sent anywhere. Turn it off on the "My footprint" page.
- **DukeGPT**: it reads the model name and the token counts Open WebUI already shows on the page. No Duke credentials or session tokens are read.
- **Sends** nothing about you anywhere. The only network request it makes is an optional daily download of the public data bundle (numbers only) from `willbreeden935-droid.github.io`. You can switch this off on the "My footprint" page.
- **You control it**: pause tracking, hide the meter per site, export CSV or JSON, delete every record. Uninstalling the extension deletes its storage.
- No account, no analytics, no advertising, no sale of data.

## Website
- Everything you type is processed in your browser tab. Files you upload (usage CSVs) are read locally and are not uploaded.
- GitHub Pages hosts the site; GitHub may keep standard server logs.

## Organizations (future)
- Organizational reporting will be aggregated (minimum group sizes) and is not designed for monitoring individual employees.
- Estimates are not audited emissions figures. Purchased AI services usually fall under Scope 3, not Scope 2.
