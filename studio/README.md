# Ararat Studio (GSoC 2027 idea #14 code challenge)

Prototype editor for Ararat's many-to-many hyperedges.

    npm install
    npm run dev     # open the printed URL
    npm test
    npm run build

Drag from a block to a junction to add a source, or from a junction to a block to add a destination.
The side panel removes connections and edits hyperedges.

## Connecting the canvas to the Northbound API (not implemented yet)

- **Live state:** poll `GET /topology` and map node status to block colour. Keep canvas positions on the client, keyed by node ID.
- **Deploying edits:** send `POST /hotswap` with `{"edges": [...]}`, using the same edge objects as the export and a Bearer token. It replaces the hyperedges only, so node changes need a workflow reload.
- **Before sending:** validate on the client, show the diff, and re-read `/topology` afterwards.
- **CORS:** the API sets no CORS headers that I found, so use a Vite dev proxy or add them on the server.
- **Feedback loops:** the backend infers them from node ID order (issue #6, PR #8), so the canvas should follow whatever that change settles on.

## Limits

Services cannot be added or edited, layout is not saved, and YAML comments are not preserved.
