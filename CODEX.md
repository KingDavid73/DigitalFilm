# Digital Film first passes

The goal is an editable starting point. You decide where the eye should go, which colors matter, and what should stay untouched. Digital Film renders the choices locally, with its own film, RAW and finishing pipeline.

## Edit inside Digital Film with ChatGPT

The native connection is a preview. It uses [Sign in with ChatGPT](https://developers.openai.com/siwc/token-sharing-open-source/) and the models available to the selected account. Access depends on plan, workspace, region and [preview limitations](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations). A separate installation of Codex is optional. A conversation in the editor starts with the selected photo and its brief. Existing ChatGPT conversations are separate.

1. Choose a starting point such as **Clean RAW** or **Film**, frame your subject and set **Export → Output for**. Click **ChatGPT → Continue with ChatGPT**. Finish sign-in in the browser and allow plan usage. Choose an available model that accepts images and tools.
2. In **Brief**, use your own words. Try “I want to see the sunlit face first, then the light through the windows. Keep the texture in the skin and the shape of the reflections.” Add references if helpful. Describe the light you like in one and the color you like in another.
3. Choose **Develop draft**. This sends the request to OpenAI and uses your ChatGPT plan or credits. A single turn can make several requests to inspect and refine the result. **Stop** cancels work in progress. A question can appear in **Chat**. Answer in the feedback field and choose **Send reply**.
4. Choose the version closest to your intention in **Review**. Try **Side by side**, **Detail** or **6× diff**. Name what still feels off, such as “I like the warmer face. Let a little more light into the room.” Choose **Refine draft**. The selected draft is the starting point.
5. Choose **Apply** for an undoable edit, or **Apply to virtual copy** to preserve the current edit alongside it. Inspect the masks, grading and named brush layers in the normal tools. Render a full output proof before exporting.

### Aim Studio lighting

Studio's angle parameter rotates the subject oval. The key_angle and rim_angle parameters independently turn the key and rim light clockwise in image pixels relative to the style's Left or Right starting direction, within −180° to +180°. Both default to zero. In the editor drag the K or R handle or use the rotation sliders. Fill remains tied to the key's shadow side. The optional key_softness and rim_softness parameters range from 0 to 100 and default to 50 to preserve each style. Lower values concentrate the transition; greater values broaden the key gradient or wrap rim light farther inward. These are independent of intensity and direction. These tools shape existing brightness without a physical depth model.

### Set light color

Use FX when the brief requests a film border or light leak. For example, `{"film_border":"35mm","border_labels":true,"frame_number":14,"leak_style":"amber","leak_side":"right","leak_amount":42,"leak_width":25,"leak_seed":4}` keeps the crop and adds a warm flare. The other border is `120`. Use `roll_side` with `roll_cut` and `roll_finish` (`burn` or `blank`) to make a partial frame. Avoid obscuring important details. The AI draft shows the inside of the photo for region alignment. Check the complete border in Fit after applying, or in the export proof.

For a warm key and cool rim, try `key_temperature: 3800` and `rim_temperature: 8200` inside `studio`. Both lights start at a neutral 5600 K and accept 2000–12000 K in 100 K steps. Lower values warm the light and higher values cool it. Changing a light leaves the photo's white balance alone. Set `amount` above zero to enable Studio and `rim` above zero to see the edge light.

Combine temperature with a gel on either light. Set `key_gel_hue` or `rim_gel_hue` in degrees from 0 to 360. Red is 0°, yellow 60°, green 120°, cyan 180°, blue 240° and magenta 300°. The starting hues are 30° for the key and 210° for the rim. The matching `key_gel_strength` and `rim_gel_strength` controls run from 0 to 100%. A strength of zero removes that gel while keeping the light's temperature.

The renderer uses the existing color channels under each light to approximate how the surface reflects it. A blue gel should show up more on white fabric than on deep red cloth. A single photo cannot recover a material's full spectral response. Inspect each lit area and any overlap before applying. To refine just one light, send only the fields that need to change.

### Mark a target area

In Brief or Review, choose **Mark area** and drag an oval on the photo. Write an individual instruction for each numbered region. Up to twelve areas can be marked on the current crop, including during a review. The assistant receives normalized ellipse bounds (top-left x/y and width/height) and each note through film_context. The marks guide selection of local masks, Studio or named brush strokes and never appear in a render or export. Save with Include edit briefs and pinned drafts to retain the notes. A changed crop or rotation suppresses the old marks.

### What leaves the computer

- Signing in and listing models require network access. Neither sends the photo. A draft request sends the current rendered preview, the selected draft when applicable, reduced references, settings, visible layer names, measurements, your brief, marked-area bounds and notes, and up to eight recent chat messages. The model can request additional local renders and detail crops of that photo. Text in images and notes may identify people or places.
- The native connection calls OpenAI directly with storage disabled on Responses requests. It does not send source files, their paths or reference filenames. Its tools cannot open other files, change the accepted edit, run commands or export. Each turn allows up to three new renders of proposals and eight model calls. Stopping a request cannot recall data already sent or undo usage.
- On Windows, the editor protects the account file with Windows data protection for the current user. **Sign out** ends the connection. **Forget** removes a saved account from this installation. **Manage usage** opens [ChatGPT settings](https://chatgpt.com/settings/usage).
- **Sessions → Include edit briefs and pinned drafts** saves the brief, protected details, latest refinement notes and at most one pinned recipe per photo in the local session file. It is off for new sessions. Reference images, chat transcripts and account credentials stay out of that file. Changing the starting edit invalidates the pin. Apply to a virtual copy if you want to keep several versions.

### Connection problems

Finish sign-in on the computer running Digital Film. If access was declined, select the account and continue again to review permissions. Use **Refresh** to update the model list. If the chosen model rejects images or tools, select another available model. For a usage limit, check **Manage usage**. You can always edit manually or use **Recipe…**.

The release tests exercise sign-in with a local test issuer and replay model responses against the real renderer. Live account authorization and model behavior need confirmation on a supported account.

## Connect local Codex once

Open a photo in Digital Film and choose **ChatGPT → External Codex → Set up**. Use a Codex client on the same computer, under the same Windows account, with a model that can see images. The installer includes the local MCP server and Python runtime. You supply the Codex client and sign-in.

- **PowerShell** — If you use the Codex CLI, select **Copy command** and run it once. It starts with `codex mcp add digitalfilm --` and includes the exact installed paths, even if you chose a custom installation folder.
- **MCP settings** — Alternatively, create a stdio server named `digitalfilm`. Copy the displayed executable into Command and add the three displayed arguments separately, in order. Leave the spaces inside file paths intact.

Restart Codex and start a fresh local chat. You can do this setup before sharing any photos. Digital Film does not modify your Codex configuration. To unregister, remove the server from MCP settings or run `codex mcp remove digitalfilm`. See [Codex MCP configuration](https://developers.openai.com/codex/mcp) for client details.

## Direct an edit through external Codex

1. Open the photo. Choose your starting look, crop and **Export → Output for**. Open **ChatGPT → External Codex**. Describe the mood, intended viewer and where the eye should go. List important details to keep intact.
2. Drop in up to four optional references or use **+ Add photos**. Choose **Overall**, **Color**, **Lighting**, **Mood**, **Composition** or **Texture** for each. Be specific about what you like. For instance, borrow the direction of the light from one frame and the shadow color from another. The crop stays under your control.
3. Choose **Share this photo**. Use **Copy prompt** and send it in your local Codex conversation. Keep the editor and panel open. Ask for a first pass, a visual check of the important areas, and a revision if needed. The client runs the model and may ask for tool permissions.
4. Open **Review**. Pick a draft and compare it with **Current** or use **Side by side** with an earlier version or reference. **Detail** inspects a region at the selected output resolution. **6× diff** amplifies absolute changes from the current edit before JPEG compression. Brightness in that view shows the size of the change, regardless of direction.
5. Put specific feedback in **Refinement notes**, then send the updated **Copy prompt** to Codex, or give feedback directly in chat. For example, “Keep the light on the ridge. Reduce the burn where it meets the trees and show me the boundary at 100%.” Notes alone do not start a model request. The latest 12 drafts remain available for review.
6. Choose **Apply to virtual copy** or **Apply**. The app renders again to check the proposal. You can undo, move a mask or adjust individual brush layers. Save the session to keep the accepted edit. Use **Preview output → Render proof** for final framing, output sharpening, sizing and compression.

### What is shared

The connection is off by default. The local client can request previews of the selected edit, including detail crops, up to four reduced reference images, your notes, adjustment values, output settings and image measurements. The client may send that material to its model. Only share photos you are comfortable sending. The tools omit source files, filenames and paths. Visible details and text in the pictures, layer names and your typed notes may still be identifying.

JPEG, PNG, WebP, TIFF and supported RAW references are limited to 512 MiB each. The editor normalizes them to display JPEGs up to 960 pixels on the long edge and strips input metadata. RAW references use the embedded camera look where available. Reference images and full draft history stay out of saved sessions. Briefs and a single pinned draft can be saved as described above.

One editor window can share at a time. **Stop sharing**, closing the panel, applying a draft or leaving the photo ends access. **Clear** also forgets the brief, references and drafts. Stopping prevents future requests. It cannot recall material already shared with a model. The local connection uses a short-lived discovery file for the active Windows user. Only enable sharing around trusted local software.

### If Codex cannot see the image

- **No tools** — Verify the paths under **Set up**. Restart the local client after registration or reinstalling to a different folder. A cloud-only chat or a separate machine cannot discover this Windows editor. Use **Recipe…** below for manual exchange.
- **No shared photo** — Choose **Share this photo** in one editor and leave it open. After sleep or a disconnect, stop and share again. Ask Codex to read the current brief again.
- **Old draft or changed edit** — Start from the new current view. The client must obtain the fresh revision before requesting another render. For a slow full-size inspection, request one region at a time.

## Exchange a recipe manually

1. Open an original, choose visible or 590 nm processing and set the intended export size and **Output for**. Crop first. For a series, choose one representative frame.
2. Choose **Recipe… → Copy brief**. Paste the brief into your chat. It contains the control ranges, current settings, framing, output choices and an opaque edit revision. It omits the original file, name, path and session address.
3. **Save preview** makes a small JPEG. Attach it along with your references. Describe what you like about each reference and anything you want to avoid. Sharing this JPEG shares what is visible in the frame. Nothing leaves the editor automatically.
4. Paste the returned JSON into **Recipe…** and run **Preview recipe**. **Show current** toggles between the same framing with and without the proposal. The High and Low readouts measure preview pixels with any channel above white or at/below black in the selected output color space. They are guides. Check the full proof for final detail.
5. Use **Apply to virtual copy** to preserve your starting point. Fine-tune the masks, Studio settings and brush layers. Save the session. Apply the global look to other photos separately from positional adjustments.

### Example requests

> Make this feel like a softly lit studio portrait. Keep the texture in the face and the lens's natural transitions. Use the existing window light from camera left. Subdue the room without making the edges of the face glow. Leave the whites neutral. This is for a phone.

> Keep the blue shadows and the natural greens in the reference. Draw the eye from the bend in the stream to the sunlit ridge. Dodge only the middle values on the ridge. Keep snow and clouds textured. Give the foreground burn its own layer. The final print will be 24 inches across.

If the reference and source have different light, name the quality you want to borrow. Use a portrait for lighting direction, a second photograph for color and your own preview for placement. The examples in the editor use fixed geometry. Move it to fit your frame.

## Editing for the viewing size

A [study of 100 photographs at different sizes](https://mmcv.csie.ncku.edu.tw/~wtchu/papers/2013MM-chu.pdf) found that the effect on aesthetic ratings varied with content. A small, bright face may still carry a picture on a phone. A narrow thread of light winding through a valley can disappear when reduced. Check whether the idea survives at the size where someone will see it.

| Destination | First visual check | Adjustment to try if it fails |
| --- | --- | --- |
| Phone | At the small preview, can you immediately find the subject? Do the bright edges of the frame pull your eye away? | Try a tighter crop on a virtual copy, a broad soft burn around a distraction, or a small lift through the subject's middle values. Check the actual JPEG. Fine texture alone may disappear at feed scale. |
| Monitor | At normal viewing size, does the image have depth without obvious halos? Then check a few edges, skin and out-of-focus transitions at 100%. | Tune local contrast and gradation first. Use low or standard output sharpening only after choosing a pixel size. Check grain on smooth areas. |
| Large print | At the expected distance, do the broad light shapes lead where you want? Up close, are the brush boundaries, sensor marks, grain and edge halos visible? | Use the actual paper size and distance. Compare Low and Standard. Matte often takes more sharpening than glossy. Print a small strip at final scale with dark texture and a bright edge before ordering the full print. |

Keep one master edit. Make creative variations with virtual copies. Output intent and sizing apply to the current export or whole batch, so select them again when you switch destinations. They do not force a crop, saturation boost, shadow lift or a new film simulation. A saved session includes one set of output settings. Use Save as to preserve a second set.

The [screen and print finishing guidance](https://www.cambridgeincolour.com/tutorials/image-sharpening.htm) and [viewing-distance controls](https://support.captureone.com/hc/en-us/articles/360002636457-Applying-sharpening-for-printing) inform these choices. Digital Film uses its own conservative, edge-weighted sharpening after sizing. Its print radius starts from a small visual angle projected through the selected pixels per inch and viewing distance. A matte setting uses a somewhat stronger and wider correction. These are estimates. A paper-specific color proof needs a calibrated display and a printer, ink and paper profile.

## Editor adapter v1

The manual recipe dialog and local Codex integration share the editor's validation and rendering code. The in-page JavaScript API is available as `window.digitalFilm.v1`. The MCP tools expose only the review workflow. Applying a change requires an editor action.

```js
const api = window.digitalFilm.v1
const current = api.read()
const recipe = {
  version: 1,
  revision: current.revision,
  settings: {
    exposure: 0.2,
    highlight_color: 65,
    studio: {style: "softbox", side: "left", amount: 75, x: 0.47, y: 0.38,
             rx: 0.28, ry: 0.43, fill: 55, rim: 42, background: -0.6,
             key_temperature: 3800, rim_temperature: 8200,
             rim_gel_hue: 210, rim_gel_strength: 25},
    add_brush: [{name: "Quiet foreground", ev: -0.3, range: "midtones",
                 strokes: [{points: [[0.12,0.86],[0.84,0.91]], r: 0.15, feather: 85, flow: 45}]}]
  }
}
const proposed = await api.preview(recipe, {mode: "fast"})
// Display proposed.jpeg and the clipping counts for review.
// After acceptance, use the one-time token from that preview.
await api.apply(proposed.token, {copy: true})
```

| Call | Contract |
| --- | --- |
| `capabilities()` | Allowed keys, ranges, steps, enums, active stock IDs, and local tool shapes. Inspect once per mode. |
| `read()` | Current state and revision, including local masks and a summary of the brush and repair layers. No file system access. |
| `preview(recipe, options)` | Stage a candidate on this revision. Fast, fit or detail mode. Detail takes normalized cx and cy. Returns an optional JPEG data URL, dimensions, one-time token and high/low counts in red, green, blue, any channel, total order. Use `image:false` for statistics alone. |
| `apply(token, {copy:false})` | Apply only the staged candidate as one undoable edit, optionally on a new virtual copy. |
| `discard()` | Invalidate the pending candidate. Only the latest preview can be committed. |

The manual dialog can bind a version 1 example without a revision to the current photo. Automated callers must always provide the revision. A change of photo, active edit or output settings invalidates an older proposal. The adapter cannot run commands, read arbitrary files, export, remove photos or send data elsewhere.

Values are absolute. A strength or grain value of 1 means 100%. Stock selection activates Film. Portrait settings merge with the existing Studio setup. Specify the amount explicitly. Local masks and brush layers append to the current work. Geometry is normalized from the top left of the cropped photograph, excluding margins. The stroke radius is a fraction of the shorter dimension. Brush names, points and tonal controls remain editable. Framing, spot repairs and export choices stay under manual control in v1.

## MCP tool sequence

| Tool | Purpose |
| --- | --- |
| `film_context` | Read the shared revision, current JPEG, brief, protected details, feedback, draft list and labeled reference images. |
| `film_controls` | Check stock IDs, control limits and valid mask and brush shapes for this mode. |
| `film_preview` | Supply the revision, a title, a rationale and changed settings. Receive a new draft, its image, clipping counts and scene measurements. |
| `film_inspect` | Inspect a draft or `current` with `fast`, `fit` or `detail`. Use normalized `cx` and `cy` for detail. Choose `difference` on a draft to compare against the starting edit. |
| `film_refine` | Branch from the chosen draft using absolute adjustments. Studio fields merge. Supplying `add_masks` or `add_brush` replaces that draft's proposed list. Original layers remain intact. |
| `film_present` | Highlight a rendered draft and summarize the choices for the photographer. The photo stays unchanged until accepted. |

Use the revision returned by the current sharing session. Make one request at a time. Inspect the previews against the brief, especially protected colors and boundaries of local edits. There are no MCP tools for browsing the disk, applying a draft or exporting a file.

For regression tests, keep a fixed set of scenes covering a backlit face, a dark landscape with bright sky, a saturated night scene and a 590 nm RAF. Record the source edit, reference roles, brief, model version, final JSON and user adjustments. Test identical replay separately from the variability of creating a new recipe. Compare clipping and exported pixels, then ask whether the intended subject, mood, light direction and protected colors survived. A valid JSON structure alone cannot answer those questions.

### Design references

- [OpenAI function calling](https://developers.openai.com/api/docs/guides/function-calling) and [model optimization](https://developers.openai.com/api/docs/guides/model-optimization)
- [Max Rive on selective midtone dodging](https://maxrivephotography.com/blogs/photography-articles/6-worst-editing-mistakes-in-landscape-photography) and [Capture One on brush flow](https://support.captureone.com/hc/en-us/articles/360002617917-Modifying-the-Opacity-and-Flow-sliders-in-the-brush-settings)
- [Portrait lighting roles](https://www.bhphotovideo.com/explora/photography/tips-and-solutions/three-point-portraiture-lighting-and-beyond) and [the role of facial geometry in learned relighting](https://research.google/blog/portrait-light-enhancing-portrait-lighting-with-machine-learning/)
- [Capture One recipe proofs](https://support.captureone.com/hc/en-us/articles/360002646358-Proofing-recipes), [Lightroom output sharpening](https://helpx.adobe.com/lightroom-classic/desktop/export-photos/export-files-disk-or-cd.html) and [printer and paper profiles](https://helpx.adobe.com/ee/photoshop/using/proofing-colors.html)
