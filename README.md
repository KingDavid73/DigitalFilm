# Digital Film

**[Download the Windows x64 installer](https://github.com/KingDavid73/DigitalFilm/releases/download/v0.27.0/Digital-Film-Setup-0.27.0-x64.exe)** · [Release notes and checksum](https://github.com/KingDavid73/DigitalFilm/releases/tag/v0.27.0)

A local RAW editor for Windows x64. Open a supported RAW file, work in Clean RAW or choose a film stock, then export an sRGB JPEG or a 16-bit ProPhoto RGB TIFF. The editor also accepts JPEG, PNG and supported RGB TIFF files.

## Install

Close any running Digital Film windows and wait a few seconds before upgrading. Run **Digital-Film-Setup-0.27.0-x64.exe** on 64-bit Windows 10 or 11. It installs into your user account, adds Digital Film to Start and offers a desktop shortcut. Setup includes a private Python runtime, the RAW decoder and all image processing packages. It performs a small JPEG and TIFF export test before finishing.

The installer is unsigned. Windows may identify the publisher as unknown. Compare its SHA-256 with the supplied checksum if you need to check the file.

Launch **Digital Film** from Start. It opens a dedicated Chrome window when available, then tries Edge or the default browser. Processing runs on the same computer. The interface talks to a local service at 127.0.0.1 with a session-specific address. Closing the last editor window ends the session after a short delay. Use **Save** to keep an editable session before closing. Export a JPEG or TIFF when you need a finished file.

## What's new in 0.27.0

**Looks** beside the film picker lets you try seven editable treatments on your own photo. Compare Clean scan, Frontier lab, Editorial film, Consumer film, Optical print, Cinema negative and Vintage darkroom. Keep your current film or try the suggested stock. Save a **Custom film stock** or include your global light and color edits in a **Signature look**. Your library stays on this computer. Export and import JSON recipes to move between computers.

Three optional **Darkroom** tools work with previews, 6× differences, sessions, group edits and exports. Existing photos keep their current rendering until you make a change.

- **Scatter** spreads highlight color into nearby areas. Try Daylight on bright paint and lower Backing to strengthen reflections around lights at night.
- **Lab** separates film exposure from push and pull development. Choose Auto for individual corrections. To process a set consistently, choose Auto on a representative photo, wait for the meter, select **Lock roll**, then copy **Film lab** with **Apply to…**. Adjust the RGB printer lights to taste.
- **Calibrate** aligns the gray reference on Portra 400, Gold 200 and Ektar 100. With any film, choose **Match scan…** to fit a color and tone adjustment from corresponding patches on your edit and a reference scan. The recipe stores the curves only.

See the [manual](manual.html#darkroom) for the controls and [processing notes](PROCESS.md) for sources and limitations. These models approximate film and lab behavior. For the most useful reference match, photograph the same scene on film and digital.

## What's new in 0.26.0

**Darkroom → Density** changes how your film responds to light before grain, scanning and paper. Leave the sliders at zero to keep your existing look. Try **Gentle** for sunlit faces, **Depth** for layered landscapes or **Bold** for strong shapes and colors.

- **Shadow rolloff**, **Midtones** and **Highlight rolloff** shape the selected film's density curve around its existing gray reference. A live graph compares the stock and edited curves over ten stops.
- **Density color** varies color separation with exposure. Move right for richer midtones and gentler shadows and highlights. Single-layer black and white stocks skip this adjustment.
- **Microcontrast** changes fine detail according to local density. Check midtone texture against bright or shaded areas at 100%.
- Use **6× diff** for the whole group, curve, color or microcontrast. Changes work with sessions, selective copy, batch exports, AI recipes and Master negative.

These controls are creative variations of each stock's response. See the [model and limitations](PROCESS.md). If you use acceleration, repeat the test in **Help → GPU acceleration** after upgrading.

## What's new in 0.25.0

Open **Grain → Emulsion structure** on any film stock. Try **Organic** on a smooth sky next to a hard edge. Switch to **Fine** for a cleaner texture or **Coarse** for more visible clusters. Existing edits keep the previous rendering by default.

- **Grain size**, **Clumping** and **Grain tone** change the stock grain before scanning or printing. Favor shadows by moving Grain tone left, or highlights by moving it right.
- **Dye spread** and **Edge detail** change how the film renders fine detail. Both work with Stock grain off.
- Toggle the section to compare with the stock defaults. **6× diff** can isolate the first three sliders, the last two or all five. Check **100%** and a proof at your intended export size.
- These settings work in sessions, selective copy, batch exports, AI recipes and the optional OpenCL path. If you used GPU acceleration, repeat the test under **Help → GPU acceleration** after upgrading.

The model uses estimated stock properties and reproducible random patterns. See [how it works](PROCESS.md) for details.

## What's new in 0.24.0

**Color → Film** adds two optional controls for Portra 400, Gold 200, Pro 400H, Ektar 100, Ektachrome E100, Velvia 50 and CineStill 800T. Select **Film color** beneath the stock to jump there. Existing edits open with their original rendering.

- **Chemistry** lets neighboring color records influence development, even in a solid color. Start at 100% or try 200% for an exaggerated comparison. The separate Interlayer effect still controls edges.
- **Scene light** estimates how the selected film would respond under daylight, shade, tungsten, fluorescent or LED light. The model integrates a plausible spectrum against each record’s sensitivity and preserves the stock’s neutral balance. Choose **Original** to bypass it. The earlier Portra option is still available as **Legacy daylight**.
- **6× diff target** isolates Chemistry, Spectrum or both together. Look for the brighter areas, then return to the normal preview to judge the result. **Apply to… → Film color · light & chemistry** transfers the new controls. They also work in AI drafts, sessions, proofs, individual exports and sets.

The models are estimates. Spectra cannot be uniquely recovered from RGB, and the interaction strengths have yet to be calibrated against paired negatives. See [model notes and references](PROCESS.md#film-color-in-0240).

## What's new in 0.23.0

**Darkroom → Paper** lets you opt into optical printing. The enlarger projects light through the developed film, including its grain. The model spreads that light through the lens and paper, develops a second set of density curves and estimates the reflected light. Slides go through a virtual internegative. **Off** keeps the current scan. At **100% Amount**, the print replaces the scanner. In between, the print and the selected scan blend in linear light before the existing Print curve.

- Try Portra 400 on **ENDURA Premier** or **Crystal Archive**, then compare the highlights on **Pearl**. Use **Fiber** or **RC** for a silver black-and-white print.
- Start with **Exposure** at zero and move in 0.1 EV steps. More enlarger light darkens the print. **Contrast** changes the paper response around middle gray. On color paper, adding **Yellow** makes the print bluer and adding **Magenta** makes it greener.
- **Enlarge** sets the optical scale from 1× contact to 16× while preserving export dimensions. Compare grain at 100% zoom. **6× diff** amplifies the difference from the selected scan. **Master negative** prints at native resolution before resizing.
- Paper settings work with sessions, Apply to…, batches, proofs and AI recipes. On eligible accelerated exports, film development can run on OpenCL. Paper processing runs on the CPU.

The profiles are creative approximations. Published references include [Kodak ENDURA E-4070](https://business.kodakmoments.com/sites/default/files/files/products/paper-endura-techpub-e4070.pdf), [Fujifilm Crystal Archive](https://www.fujifilm.it/aree/prodotti/cartaFotografica/pdf/Crystal%20Archive%20Paper%20%20-%20AF3-198E.pdf), [Fujifilm Pearl](https://asset.fujifilm.com/www/us/files/2020-02/04d1bef46c15a1881cb15f3e3a9f46d1/Fujicolor_Crystal_Archive_Paper_Pearl.pdf), [Ilford Multigrade FB Classic](https://www.ilfordphoto.com/amfile/file/download/file/1748/product/735/) and [Ilford Multigrade RC](https://www.ilfordphoto.com/wp/wp-content/uploads/2021/01/MULTIGRADE-RC-Papers-J20.pdf). Density curves, channel overlap, light spread and filtration include estimates. The simulation covers diffuse reflection only. It cannot predict a specific lab print or reproduce angle-dependent sheen.

## What's new in 0.22.0

**Darkroom → Scanner** gives each film five optional scan profiles. Compare Frontier's deeper blacks with Noritsu's more open shadows, try Drum for restrained fine detail, Minilab for bolder color, or Neutral for a quieter starting point. **Original** preserves the existing stock scan. The profiles approximate lab styles using optical sampling, local contrast, tone response and color separation. They have no measured hardware calibration. **Amount** blends each profile with Original. **6× diff** isolates the scanner at the current preview size. Scanner edits travel with sessions, selective copy, batch edits and AI recipes.

**Export → Film render → Master negative** develops and scans the cropped frame at native resolution before reducing it in linear light. Use this for small prints, fine grain, tiny lights or multiple output sizes. The first render can take as long as a full-size export. One unchanged developed frame (up to 768 MiB, about 585 MiB for a GFX 50R) can be reused in RAM for later sizes and formats. It never creates a negative file. Output grain, borders, margins and output sharpening run at delivery size.

**Direct** remains the default and develops at the requested size. Full-size exports match between modes. Film render applies to individual and batch exports and **Preview output → Render proof**. Quick previews stay fast. Clean RAW, Camera and 0% film bypass both features. The separate **Output for → Master** option controls sharpening.

## What's new in 0.21.0

**Help → GPU acceleration → Test & enable GPU** runs a local speed and accuracy check. The toolbar also has a CPU/GPU button on wider screens. The editor starts on CPU. You can switch back with **CPU only** at any time.

With an eligible GPU, full export proofs and single or batch exports with a film effect and at least 2 million photo pixels use OpenCL for the stock curves, spatial detail, interlayer response, stock grain and scan conversion. The size check excludes borders and platform margins. With Master negative, it uses native cropped dimensions. Fast, Fit, 100%, Clean RAW, Camera and small Direct exports keep the CPU path. RAW decoding, optical effects, random field generation, the separate scan grain layer, finishing and file encoding remain on CPU.

The Windows installer includes the OpenCL bindings. The graphics driver needs an available OpenCL 1.2 or newer GPU with a compiler, double precision (cl_khr_fp64) and at least 1 GiB of device memory. No separate CUDA toolkit is required. When several qualify, the editor prefers a discrete card and then the largest reported memory.

The test uses synthetic bands with Portra 400 at the pixel scale of an 8256-pixel frame. It times three concurrent bands including transfers, averages per band and takes the median of three warmed runs. It also checks Classic grain, a slide stock and monochrome. The GPU must take at most 95% of the CPU time and stay within 0.00001 maximum absolute linear RGB error. Results describe the tested film stage. Whole-file speed depends on the photo, settings and computer.

The preference is local to this computer. **Auto** means a previously tested device will be checked on the next eligible render. A changed driver, device or kernel requires a retest. If an accelerated render fails, the app retries the entire image on CPU and disables acceleration. Open the dialog to see which path handled the last export or full proof.

## What's new in 0.20.0

**Export set…** automatically numbers visible 35 mm and 120 film borders in the order shown. With **Number frames in order** checked, the first selected photo with edge markings supplies the starting number. Change **Start at** to continue an earlier roll. Check the numbers beside each filename before exporting.

Unchecked photos and photos without visible markings take no number. After 99 the next frame is 1. A paused set resumes in the same dialog, and failed frames keep their numbers for retries. Turn numbering off before starting to keep each photo’s own FX number. This only affects the files you export. Individual exports and your saved edits stay as they were.

## What's new in 0.19.0

The new **FX** panel beside Darkroom has three independent controls. They start off and work with Film, Clean RAW and Camera.

- **Film border** adds a perforated 35 mm strip or slim, unperforated 120 edges. Edge markings follow your selected stock. Set the frame number or hide the markings. The printed bars and letters are simulated.
- **Light leak** adds an Amber, Ruby or Prism flare. Choose an edge, set the amount and width, then try **New pattern**. The pattern number recalls the same leak on that photograph.
- **End of roll** obscures part of the frame with a bright **Burned** edge or a dark **Unexposed** strip. Choose the edge and set the cutoff from 1% to 90%.

Try Portra 400 with a 35 mm border, a small Amber leak on the right and 12% burned from the left. Use **6× diff** to isolate the change inside the picture. **Fit** shows the full border. Full-size export adds the film outside your crop, while a custom long edge or platform size includes the border in the chosen output dimensions. Film scale stays independent. Save the edit in a session or use **Apply to…** to share it across a set.

## What's new in 0.18.0

In **Light → Studio → Light color**, choose **Key** or **Rim**. Each light has its own temperature (2000–12000 K), gel swatches, continuous hue and gel strength. Try a 3200 K key and 9000 K rim, with Rim raised to 60%. Both lights default to 5600 K with no gel, preserving earlier edits.

Light color follows the direction and softness of each source. The renderer combines the light reaching a pixel with its existing color, so differently colored surfaces respond differently. Fit the subject oval carefully since Studio cannot determine depth or occlusion. The settings also travel with saved sessions, Studio copy/paste, exports and ChatGPT or Codex recipes.

## What's new in 0.17.0

**Light → Studio** adds independent **Key softness** and **Rim softness** controls. Set 0% for a hard directional light, 50% to retain the chosen style, or 100% for a broad light with gradual falloff. A softer rim reaches farther inward from the subject edge. Fill, rim intensity, light direction, and oval geometry remain independent. These are tonal approximations of apparent source size, not a reconstruction of cast shadows or 3D geometry. Existing edits use 50% and keep their previous appearance. Both adjustments work in AI recipes, sessions and exports.

## What's new in 0.16.0

**Light → Studio** now has independent **Key rotation** and **Rim rotation** sliders from −180° to +180°. Drag the golden K or cyan R handle on the photo to aim that light, holding Shift for 15° steps. Light direction stays separate from **Oval rotation**, which aligns the subject area. Left and Right restore the preset starting directions. Existing edits without rotations render as before. The same controls work in AI recipes, saved sessions and exports.

## What's new in 0.15.0

- Open folder and Open photo share a remembered source location. Export → Save to uses its own remembered destination. Opening or exporting a set will never replace the other preference.
- In ChatGPT, choose **Mark area** and drag an oval on the photo. Give up to twelve numbered areas their own instructions or protection notes. The same notes are available in External Codex and draft refinement, and can be saved with the session brief. They are guides for selective editable adjustments and never appear in exports.
- The offline manual includes both workflows.

## What's new in 0.14.0

**Help → User manual** opens the [illustrated manual](manual.html) in a separate browser tab or window. It ships with the Windows installer and works offline. Press **F1** in the editor for the current tool, or use the **?** in Browse. Help also links directly to keyboard shortcuts, camera support and troubleshooting.

- Follow a first edit from folder to export, apply a look to a set, or find a specific control in 26 chapters.
- Compare four renderings of the same GFX 50R photograph and inspect 100% grain samples at two film scales.
- Press **/** to search, click an illustration to enlarge it, or choose **Print manual** for the complete guide.

When running from source, keep the `manual-images` folder beside `manual.html`. Open the HTML locally to read it outside the editor.

## What's new in 0.13.0

### Try a RAW file from another camera

Open a folder or choose **Open photo**. Start with **Clean RAW**, try **Camera** to estimate the embedded look, or choose **Film**. The same controls, masks, optional ChatGPT workflow, copy and paste, and JPEG or TIFF export are available across camera brands.

| File | Compatibility in this release |
| --- | --- |
| Fujifilm RAF | Existing workflow. GFX 50R and converted X-E1 are the reference cameras. |
| Canon CR3 | Sample checks on EOS R5, R6 Mark II and R7. Older CR2 files are also accepted. |
| Nikon NEF | Sample checks on Z6 II, Z7 II and Z8. Choose standard or lossless compressed RAW. HE and HE★ files on some bodies are unsupported. |
| Sony ARW | Sample checks on A7 III, A7 IV, A7R V and a6700. |
| DNG, ORF, RW2, PEF, NRW, SRW | Experimental. Decoding depends on camera, compression and file variant. |

These are sample-level checks, with one file per listed Canon, Nikon and Sony body from [Photography Blog](https://www.photographyblog.com/). A successful camera preview alone does not test the RAW image. Firmware, reduced sizes, burst formats, pixel shift and unusual compression can change compatibility. See the [LibRaw list](https://www.libraw.org/supported-cameras) for decoder details. The installer uses rawpy 0.26.1 with LibRaw 0.22.0.

**If something looks wrong**, try a standard full-size RAW and compare it with the camera JPEG. Include the model, file extension, RAW size, recording mode and what happened in your feedback. A sample is optional. Share only images and metadata you are comfortable sharing. A compatible 16-bit RGB TIFF can serve as a fallback.

**Camera** requires a readable embedded rendering. The browser falls back to a reduced RAW conversion when possible. Sensor dust transfer on new formats requires a verifiable camera body match. The specialized 590 nm workflow stays with RAF files.

## What's new in 0.12.0

### Direct a first draft with ChatGPT (preview)

Open a photo and choose **ChatGPT → Continue with ChatGPT**. Authorize use of an eligible ChatGPT plan or credits in the browser. This route works inside the editor without a separate Codex client or API key. [Read the setup and privacy guide](CODEX.md).

1. Describe the feeling you want and what should stay the same. Try “The quiet before a summer storm. Let the yellow nose catch the last sunlight. Keep the blue wings believable and stay in Clean RAW.” You can add up to four references and say what to borrow from each.
2. Choose **Develop draft**. ChatGPT can request local renders, inspect the results, and revise editable settings, masks, Studio lighting and Dodge & Burn layers. Check **Chat** for questions and **Review** for drafts.
3. Select a draft, add feedback and choose **Refine draft**. Compare it with the current edit, an earlier version or a reference. Use **Detail** and **6× diff** to check small changes.
4. Choose **Apply to virtual copy** to keep both versions, or **Apply** to update the current one. Only you can apply or export.
5. To revisit an unfinished direction, choose **Pin draft** and enable **Include edit briefs and pinned drafts** in Sessions. One proposal per photo can be restored while its starting edit remains unchanged.

Each request shares rendered previews, selected reference previews, notes, recent conversation and settings with OpenAI. Original files stay on your computer. Plan availability varies. Normal editing works offline. The **External Codex** option and manual **Recipe…** workflow are still available.

## What's new in 0.11.0

### Edit with Codex

Open a photo and choose **ChatGPT → External Codex → Set up** to connect your local Codex client once. Digital Film includes the MCP server. The model runs through your own Codex account. [See setup, examples and troubleshooting](CODEX.md).

1. Describe the look, what should stay unchanged and where the viewer should look. Add up to four reference photos. Give each a role such as **Lighting** or **Color** and explain what to borrow.
2. Choose **Share this photo**, then **Copy prompt** and send it to your local Codex chat. The model can see the actual rendered previews, read the available controls, and try editable film settings, grading, masks, Studio and named Dodge & Burn layers.
3. Use **Review** to compare drafts, your current edit and the references. Check **Detail** and **6× diff**. Enter refinement notes and ask Codex for another pass. Each revision leaves the previous version available, up to 12 drafts.
4. Choose **Apply to virtual copy** to keep your original edit alongside the proposal. You can also apply directly and undo. Save the session to keep accepted edits.

Sharing is opt-in for one photo. The bridge provides preview images, including requested detail crops, reference previews, settings and your notes to the local client, which may send them to its model. It has no tool for applying, exporting, browsing folders or reading the original files. **Stop sharing** or close the panel to disconnect. **Recipe…** still works without a connected client.

## What's new in 0.10.0

### Repair a spot

Press **J** or choose **Light → Repair**. Click a blemish or drag over a small mark. **Heal** blends nearby texture into the surrounding color and light. **Clone** copies the sampled pixels. Drag either pin or **Alt-click** to choose a source. Use **[** and **]** for diameter, **H** to hide pins and **Space + drag** to pan at 100%. Feather and opacity control the blend. A dragged stroke uses overlapping spots, with a limit of 256 spots per photo. Undo reverses the stroke.

**Dust** marks a sensor spot by hand. **Dust view** increases local contrast to help you see it. **6× diff** isolates the changes. These views never export. Repairs are anchored to the uncropped original, before straightening, film and grain.

To reuse marked dust, open **Apply to…** and explicitly select **Replace sensor dust (matching RAWs)**. This replaces only the dust spots on matching targets, carries over active marks, maps orientation and chooses a fresh sample per photo. The app checks the camera model, sensor geometry and body identifiers when present. For RAFs with both identifiers missing, verify that the photos came from the same body. Other formats need matching body identifiers. Quick paste never transfers repairs. Heal and Clone always stay with their photo.

### Shape the light

- **Light → Studio** opens a movable, rotatable subject guide with Softbox, Split, Beauty, Low key and High key setups. Place the oval, pick the brighter side and set Intensity. Fill opens the shadow side, Rim lifts the far edge and Background adjusts the surround in stops. The model shapes existing light using a soft ellipse and the scene brightness. It cannot infer facial geometry, reconstruct clipped detail or cast new shadows. Use **Without Studio** and **6× diff** to check the result.
- **Light → Dodge & Burn** opens up to 12 named layers, separate from the eight local masks. Paint on a positive EV layer to lighten or a negative one to darken. Repeated low-flow passes build gradually. Choose All, Shadows, Midtones or Highlights. Try a Midtones lift along a ridge and a separate soft burn on the lower foreground. **Alt** erases, **Shift-click** connects a line, **M** shows the mask. Zoom magnifies the fitting preview. Use the rendered output proof for final pixel inspection. Each photo supports 300 strokes and 6,000 path points.
- **Apply** commits a tool's preview as one photo edit. **Cancel** keeps the prior version. Reframing repositions the lighting. Global paste leaves it in place. Select Studio or Dodge & Burn explicitly in **Apply to…** only when the compositions align.

### Save work and compare versions

**Ctrl+S** saves a named session. **Ctrl+Shift+S** saves a new version. **Sessions** restores open photos, settings, virtual copies, selected frame, saved picks, export group and output settings. There is no import or automatic save. **+ Virtual copy** starts from your current adjustments, shares the source and keeps an independent edit and export name. Removing a copy leaves the original photo alone.

Open photos from disk when you want to save a session. Files dragged directly into the browser are temporary. Session files contain local paths and recipes. Keep the originals in place. Missing or changed photos are skipped, and partial restores require Save as. On Windows the session directory is `%LOCALAPPDATA%\Digital Film\sessions`. Back up its sibling `.session-key` along with the sessions. The remembered OneDrive or other export folder remains a separate app preference.

### Preview the destination

Under **Export → Output for**, **Master** preserves the usual export. Choose **Phone** or **Monitor** for screen work. Choose **Glossy print** or **Matte print** and enter the intended long edge and viewing distance in inches. Set output sharpening to Off, Low, Standard or High. The finish applies to single and batch exports after sizing. It leaves the creative sliders, crop and resolution selection intact. Print size sets the density tag to the nearest whole ppi. Print shops may override the tag.

**Preview output** starts with a fast approximation. **Render proof** performs the full export calculation in memory. JPEG uses the actual encoder and quality, including platform margins. A TIFF proof converts the finished 16-bit ProPhoto values to an sRGB image for display. Click to inspect at 100% or drag to pan. Neither preview writes a file. The phone layout targets 390 CSS pixels across. The print view estimates viewing angle from a reference display and can fit or pan. It does not predict an app's recompression, your monitor calibration, ink or paper color. Check a small physical print for critical work.

### Try a first pass from Codex

Use **Recipe…** next to Undo. Choose **Copy brief** and **Save preview**. Share those in your chat along with the intended result and references. Paste the returned JSON into the editor, preview the proposed adjustments, toggle **Show current**, and choose **Apply** or **Apply to virtual copy**. **Soft portrait** and **Mountain light** are built-in examples. Each is a starting point with editable controls and shapes.

The manual workflow shares only what you copy or attach yourself. The [first-pass guide](CODEX.md) explains the versioned editor commands and supported settings.

## What's new in 0.9.0

### Local masks

Choose **Light → Masks**. Add up to eight adjustments to a photo. Use Fast or Fit to position the shapes and 100% to inspect the result.

- **Shift+M** adds a radial mask with a gentle subject lift (+0.30 EV) and background reduction (−0.25 EV). Drag the center, pull a side to resize or drag the curved arrow to rotate. The **Angle** field accepts tenths of a degree. Drag outside the oval to redraw it.
- **M** adds a linear gradient starting at −0.35 EV. Drag from full effect toward zero, then move either endpoint to change the angle or extent. Move the center to shift the whole gradient.
- **O** toggles a red overlay for the selected area. **H** toggles guides. With the guide focused, arrow keys move, Shift+arrows resize and **[** or **]** rotates by a degree. **Invert** flips the shape. **6× diff** shows the selected mask's contribution, including any outside adjustment.
- **Tone and color** offers local contrast, shadows, highlights, clarity, warmth, tint and saturation. **Luminance range** limits the adjustment to a brightness range. To darken a sky while leaving dark branches alone, lower exposure on a gradient and raise **Low** until the branches drop out of the overlay. Adjust **Softness** to blend the transition.
- Use the selector or a numbered pin to switch masks. You can duplicate, disable or delete each one. **Reset edits** clears the local adjustments and luminance limits while keeping the shape. **Done** returns to Light.

**Copy** and quick **Paste** preserve each photo's masks, framing and lens corrections. **Apply to…** lets you replace masks or copy individual correction groups explicitly. Guides, overlays and differences never export.

### Lens corrections, curves and clipping

Under **Light → Lens corrections**, adjust Midpoint, Roundness and Feather for the existing Vignette amount. Protection limits positive lifts near the corners. This correction stays centered on the lens when you crop. **Post-crop** gives the final composition a separate vignette. For visible-light shots, **Cleanup** reduces narrow purple and green fringes and veiling glare. Check at 100%. **6× diff · all** compares all three tabs together.

Open **Darkroom → Print → Point curve** to add or drag luminance points. Use the input and output fields for precise values. The endpoints set black and white. Use **[** and **]** to select a point, arrows to move it or Delete to remove an interior point. **Reset curve** keeps the print sliders. **Color → Highlights** now checks shadow clipping as well as highlight clipping in the selected export space.

### Undo and redo

Use **Ctrl+Z** and **Ctrl+Y** (or **Ctrl+Shift+Z**) for up to 60 steps on the current photo, including mask drags, curve edits, cropping and Reset all. The arrow next to **Apply to…** still undoes a batch transfer separately. Undo history lasts until you close the editor or open a saved session. Saving preserves the current adjustments.

## What's new in 0.8.0

Open **Color** to find three new tools. They start neutral, so your existing stock looks stay the same.

- **Highlights** helps keep bright colors distinct as they approach white. Try **50%** on sunlit paint or neon, then compare **Off** and **100%**. **Show clipping** estimates which channels exceed white in the selected export format, sRGB for JPEG or ProPhoto RGB for TIFF. Retention starts at 0% and cannot recover detail lost at capture.
- **Grade** lets you tint shadows, midtones and highlights independently. Drag away from the center of a wheel for a stronger tint. **Balance** favors the shadows or highlights, **Overlap** softens the transitions and **Strength** scales the whole grade. Double-click a wheel to reset it.
- **HSL** adjusts hue, saturation and luminance across eight color ranges. Choose **Pick color**, select the adjustment and drag vertically on the photo. **Show range** displays the affected area in white, with gray for partial influence. Press Esc to leave the picker.

Each group has its own checkbox, **Reset group** and **6× diff**. Black in the difference view means unchanged. Use **Copy** and **Paste** to reuse an edit or **Apply to…** to send selected groups to a set. Clipping, range and difference previews stay out of exported files.

## What's new in 0.7.0

In **Export → Save to**, click **Change** and select a folder on your computer, including a synced OneDrive folder. Single photos, dropped files and sets all save directly into that folder. You can also change it in **Export set**. OneDrive handles syncing.

Digital Film remembers the choice across restarts in `%LOCALAPPDATA%\Digital Film\export-folder.json`. The setting stays separate from photo edits. **Use default** clears it. If a folder is missing or unwritable, reconnect it or choose another destination and click **Retry**. A paused batch resumes at the affected photo. Files already saved stay where they are.

## What's new in 0.6.0

Open **Darkroom** beside Grain. Each group has its own bypass checkbox, **Reset group**, and **6× diff**. Changes start off neutral, so loading a stock gives the same result as in 0.5.1. Use **Apply to…** to transfer any combination of these groups to other picks.

- **Glow** works on every film, including 590 nm IR. Leave halation on Stock, turn it Off, or choose Custom for amount, radius, threshold and warmth. Monochrome reflections stay neutral. Bloom spreads bright light and Diffusion softens local contrast. The Halation, Bloom and Diffusion presets reproduce the individual effect settings. Gentle, Neon and Mist combine them. Hold a solo button to isolate one glow component.
- **Print** works in all starting modes. Control black and white points, toe, midtone contrast, shoulder and fade. Try Soft, Punch or Matte. The graph shows the current print response against a diagonal reference.
- **B&W** offers yellow, orange, red, green and blue lens filters for Tri-X 400, HP5 Plus and Delta 3200. Filter strength and exposure compensation are independent. Finish with neutral, warm or selenium toning. The filters are RGB approximations. They stay separate from the infrared modes.

To compare, toggle the group checkbox or click **6× diff** to see the absolute difference from the group's defaults. Black means unchanged. Inspect at 100% for small reflections and edge detail. Click again to return to the photo. Only difference mode needs the extra preview render. Solo and difference views never affect exports. As with other finishing controls, Print stays active in Film's Before view. Use its checkbox to compare the print alone.

## What's new in 0.5.1

Pick photos in Browse, then edit any picked frame to open the picked set together. The editor shows a collapsible filmstrip below the photo. Click a thumbnail to switch frames, or use the arrows beside the filename. Each photo keeps its own edits. Thumbnails display the source preview and are loaded only as needed. The RAW is developed when selected.

## What's new in 0.5.0

### Edit a set

1. In **Browse**, press **P** to pick a series, then **Enter** to edit a reference frame.
2. Adjust that photo, then choose **Apply to…**. Choose Picks, Open photos or Folder. Select the settings to reuse and Shift-click to select a range of photos. To carry over just the lens effect, click **None** and check **Lens rendering**.
3. Review individual photos. While viewing a member of the last set, choose **Export set…** to review the list, including the source. Uncheck any frames you want to skip. Each file keeps its current edits and crop, with the same export format and size setting. You can stop after the current image and resume the remaining selection in the dialog.

For one photo, use **Copy** (Ctrl+C), switch photos and **Paste** (Ctrl+V). Ctrl+Shift+C and Ctrl+Shift+V also work in the editor. Copy takes a snapshot inside Digital Film. Choose **Apply to… → From** to use a copied snapshot for a group later.

Quick paste leaves crop, straightening, lens corrections and masks alone. Include them explicitly in **Apply to…** if the compositions match. Auto exposure and As shot use each recipient’s own data. IR reference points and scan grain seeds stay with each photo. Incompatible modes and unavailable photos are skipped. The undo arrow reverses the last paste or group edit, preserving photos you have adjusted since. Save a session to keep edits and the picks among your opened photos.

### Light and lens rendering

- **Contrast** sits directly below Exposure. Increase it for stronger overall separation around middle gray. Lower it for a gentler result.
- **Texture** targets fine surface detail. **Clarity** targets broader shapes. Both can also soften detail.
- **Light → Lens rendering → Gradation** redistributes separation within dark and light tones. Raising it adds separation in the lower and upper midtones and softens transitions near middle gray. Lowering it reverses that tradeoff.
- **Microcontrast** works on subtle local variations, with less effect on flat areas and strong edges. Inspect at **Full size → 100%** for a native-pixel view. Fast and Fit approximate fine detail.

Try **Summicron** for gentle transitions (+48 Gradation, +14 Microcontrast), or **Planar** for stronger local definition (+10, +55). These are creative starting points inspired by photographs from two 50 mm lenses. They change only these two sliders. **Neutral** resets both. All five new sliders default to zero and work in Clean RAW, Camera, Film and IR.

### Crop in either orientation

Press **C** or click **Crop / level**. Draw a rectangle, drag its edges to resize or drag inside to recompose. Choose Free, Original, Square or a fixed ratio. Press **X** to switch between portrait and landscape. For a vertical crop from a horizontal GFX image, select **4:5**, then drag the frame over the subject. The dimensions show native pixels before any export resize.

Use arrow keys to nudge the crop by one pixel or Shift+arrows for ten. **R** switches to rotation, **G** toggles the grid and **Enter** applies. **Clear crop** keeps the angle. **Reset** inside this tool restores the original framing and angle. Masks follow recropping and straightening, even if a handle moves off the photo. Use Recenter to bring a shape back. If a crop excludes an IR sample, Digital Film reports the change and returns to automatic IR balance.

## Browsing and RAW editing


### Browse before editing

Click **Open folder** or drop a folder on the Windows shortcut. Digital Film lists the photos directly inside that folder in filename order. **RAW only** starts on if the folder contains RAW files. Uncheck it to include JPEG, TIFF and PNG. The filmstrip reads visible thumbnails, and the viewer keeps a few adjacent previews in memory. No import, catalog, sidecars or thumbnail database are needed.

| Action | Shortcut |
| --- | --- |
| Move between photos | Left / Right, Home / End |
| Show only the photo, then return | F |
| Inspect original pixels, then fit | Space or click the image. Drag to pan at 100%. |
| Mark or unmark a photo | P. Click **Picks** to review the shortlist. |
| Edit the current photo | Enter |
| Return to the browser from editing | B |

**Camera** in the browser shows the preview stored in the RAW file when available. **RAW** decodes the original with basic corrections. **100%** always reads original pixels, even from Camera view. The first RAW decode can take a few seconds. Save the session before closing to keep opened edits and their picks. Picks on photos you have only browsed are temporary. Your files stay in place. Use Export to save a result.

### Choose a starting look

New visible-light RAWs opened from the browser start on **Clean RAW**. Directly opened non-Fuji RAW files also start there. Directly opened visible-light RAFs keep the **Film** starting point. The X-E1 still defaults to **590 nm IR**. Switch at the top of the sidebar without losing your light or color adjustments.

- **Clean RAW** uses the camera white balance and the editor's baseline processing. Auto exposure, sharpening and noise reduction can each be switched off.
- **Camera** estimates color and tone from the embedded rendering and applies that look to the full-resolution RAW. It can pick up the character of the in-camera simulation and custom recipe. It cannot reproduce every local correction, and it needs a usable camera preview.
- **Film** offers 19 standard profiles. **590 nm IR** adds seven looks for a converted camera. All 26 stocks offer film scale, three-speed grain and scan grain. All 21 color stocks support crossover and interlayer effects. The development menu and optional daylight spectral response are Portra 400 experiments.

### Level a photo and adjust the light

Press **R** for rotation in **Crop / level**. Drag left or right to rotate. Hold Shift to slow down or use the − and + buttons for 0.01° steps. Zoom up to 8× with the wheel or buttons, then hold Space and drag to pan. **G** toggles the grid. The amber horizontal guide stays visible. **Draw horizon** lets you trace a tilted edge. **Apply** trims exposed corners and respects your chosen crop. **Cancel** or Escape discards the change.

Under **Light**, raise **Vignette** to lift dark lens corners or lower it to darken the edges. Open **Masks** for radial and linear local adjustments. See the [mask controls](#local-masks) above.

### Export for a destination

Choose **Export → Size**. Sharing presets select sRGB JPEG and show the final pixel dimensions. Fast and Fit show any charcoal margins used to preserve the whole image. A 100% crop shows the actual image pixels. Switching from a sharing preset to TIFF restores Full size. The usual custom long edge is still available.

| Preset | Output |
| --- | --- |
| Instagram feed | Up to 1080 px wide. A GFX 4:3 frame gives 1080 × 810 or 1080 × 1440. |
| Instagram portrait / square | 1080 × 1350 / 1080 × 1080 |
| Stories | 1080 × 1920 |
| Facebook | 2048 px long edge |
| Flickr Free / Pro | 2048 / 6144 px long edge |
| 500px | 2048 px short edge, up to 12000 px on the long edge |
| Pinterest | 1000 × 1500 |
| 4K TV | Fits within 3840 × 2160 |

These are convenient sharing sizes. The presets preserve aspect ratio and never enlarge the image content. [Processing notes](PROCESS.md#browsing-and-editing-in-040) cover the approximations and sizing references.

## Color and development in 0.3.0

The new controls start at the 0.2.0 look. Each photo keeps its own settings for the session.

- **Color → Vibrance** runs from −100% to +100%. Raise it to lift muted colors while keeping stronger colors and warm skin tones in check. **Saturation** adjusts colors more evenly.
- **Color → Color crossover** lets shadows and highlights take on different casts. Click **Off** for the usual scan, **Shared slope** for the 100% trial setting or **Strong** for 200%. It works on all 21 color stocks, including six 590 nm IR looks. The effect depends on the stock.
- **Portra 400 → Development** offers **EI 400 · Normal**, **EI 800 · Push +1** and **EI 200 · Pull −1**. Each includes the exposure index change. To isolate development, compare either one with **Normal** at the same EI. Leave the Exposure slider alone for this comparison.
- **Daylight spectral model** is an optional Portra 400 experiment. It estimates how the film layers might respond to the colors in the photo under daylight. See [model assumptions and limits](PROCESS.md#color-and-development-in-030).

### Recreate the GFX 50R trial

Choose Portra 400 at 100% strength. Use Auto exposure, As shot white balance, Sharpening and Noise reduction on, and **35 mm** scale. Set Vibrance and Saturation to zero. Leave Interlayer effect and Scan grain off. Use **Full size** and **100%** to inspect texture.

| Look | Development | Color crossover | Daylight spectral model | Stock grain |
| --- | --- | --- | --- | --- |
| Shared slope | EI 400 · Normal | 100% | Off | Off |
| Push one stop | EI 800 · Push +1 | 0% | Off | Off |
| Combined + grain | EI 800 · Push +1 | 100% | On | Original at 100% |

## Stock grain and film scale

The **Grain** tab has three controls for the stock itself. They work independently of the optional Scan grain finish.

- **Emulsion** starts on **Auto**. It estimates texture for Fast, Fit and the comparison grid. At 100% and on export it computes separate fast, medium and slow grain populations in every film record. **Full** also does this in reduced previews. Both modes give the same export at a given resolution. **Original** uses the 0.1.0 grain model.
- **Film scale** starts at **645**. Try **35 mm** for more enlargement at the same framing. It also changes how far light spreads and how large halos appear on stocks with halation.
- **Interlayer effect** is an optional, subtle adjustment to color at edges during development. It works with Stock grain off. Single-record black-and-white stocks skip it.

To reproduce 0.1.0, choose Original, 645 and leave Interlayer effect off. The new model uses statistical estimates. No GPU or additional downloads are needed. See [the model notes](PROCESS.md#emulsion-and-development-in-020) for limitations.

## Develop a photo

1. Select **Open photo** or drop photos on the Digital Film shortcut. Arrow keys switch frames. Settings follow each photo while its session is open.
2. Choose **Film** for the 19 visible-light stocks. X-E1 RAFs start in **590 nm IR** with seven looks. For an unconverted X-E1 choose Clean RAW or Film. The camera model alone cannot identify a filter conversion.
3. Start with the **Fast** preview, adjust light and color, and use the grid to compare stocks. **Before** toggles the edited base conversion. Film strength spans 0–300%.
4. For the orange-filter Aerochrome reference, use **590 nm IR → Aerochrome 1443 → River**. Leave **Stock grain** at 100%. Open **Grain → Aerochrome** to add the optional scan texture. Choose **Full size** and **100%** for a native crop.
5. Choose a long edge and output format, then export. A JPEG or TIFF contains the combined grain layers. The original file stays untouched.

By default, **Open photo** and files passed directly to the launcher export into a **Developed** folder next to the originals. Dropping onto the browser window uses temporary copies. The installed app saves those exports under **Pictures → Digital Film → Developed**. Repeated exports get unique names.

To remove the application, close all editor windows, wait a few seconds and select Digital Film in Windows Installed apps. Photos and exports stay in place. The dedicated browser profile under `%LOCALAPPDATA%\Digital Film\Browser` is separate from the installed program files.

## Run from source

The older convenience launchers are still included for development. With 64-bit Python 3.12 installed on Windows, double-click **Start Digital Film.cmd**. This path uses a local virtual environment, downloads dependencies on first use and opens a browser tab. **Compare 590nm Sample.cmd** is a separate batch comparison helper. [Source launcher instructions](START-HERE.txt) cover both.

For development with a Python 3.12 environment, use the following commands from the repository root.

```sh
python -m pip install -r requirements.txt
python -m unittest discover -v
python desktop.py --self-test
python desktop.py
```

With Node.js 20 or newer, run `node --test test_export_set.js` to check frame numbering in the batch exporter.

To run the OpenCL integration checks on a compatible GPU, set `DIGITAL_FILM_TEST_OPENCL=gpu` and run `python -m unittest test_gpu_engine -v`. On Linux, a separate test environment with `pocl-binary-distribution` can use `DIGITAL_FILM_TEST_OPENCL=software` for kernel accuracy checks. The production selector ignores CPU OpenCL devices.

## Build the Windows installer

Install Python 3.12 with pip and [NSIS 3.11](https://nsis.sourceforge.io/) with its amd64-unicode target. Set the `MAKENSIS` environment variable to the compiler path if it is outside PATH and the normal Windows installation location. Run the following from the repository root.

```sh
python packaging/build.py
```

The build checks the SHA-256 of every downloaded archive. It stages the embedded interpreter, Windows x64 wheels, editor and license notices, compiles the launcher, then writes Setup and its checksum to `dist/`. It can also cross-compile from Linux with NSIS. No photos are needed. The installed runtime can be tested on Windows with the following PowerShell command.

```powershell
$dir = Join-Path $env:LOCALAPPDATA 'Programs\Digital Film'
& "$dir\runtime\python.exe" -B "$dir\app\desktop.py" --self-test
```

The [Windows workflow](https://github.com/KingDavid73/DigitalFilm/actions/workflows/windows.yml) runs when the version file changes on main or when started manually. It checks installation, the displayed version, JPEG and TIFF rendering, regression tests and clean removal. Publication follows successful tests. These automated tests do not operate the Windows file picker.

For a feature release, increment the minor version and reset the patch number in `packaging/version.nsh`. Use a new patch number for fixes. This single file supplies the installer, launcher and editor versions. Update the download links and features above in the same change.

See [the processing notes](PROCESS.md) for film models, infrared limitations, calibration and sources, and [third-party notices](THIRD-PARTY.md) for components.
