# Frontend entry point

`src/main.js` loads the styles and the existing `src/legacy-app.js` renderer directly into `#app`. The previous React wrapper only created that container and delayed loading the renderer, so React is no longer on the startup path.

Install dependencies using `npm ci`, then run `npm run dev`.
