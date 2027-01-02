# Digital Film · RAW editor

## Film processing in 0.27.0

Scatter, lab adjustments and calibration are optional. At their defaults the previous film pipeline is unchanged. The controls operate at different stages. The same scan curve or printer lights on different underlying stocks can produce different results.

### Internal reflections

**Light scattering.** The optional scatter stage reads the linear film records before development. Threshold is measured in stops relative to 18% gray. At zero the model includes ordinary sunlit edges. Higher values isolate bright windows, lamps and specular highlights. Color mixes the peak excitation with each film record’s share of the highlight. At 100% a blue source primarily excites the blue record, subject to the chosen stock’s sensitivity. Color has no effect on monochrome film.

The tight component redistributes a small part of the highlight across adjacent areas, with a higher fraction for speculars. The wider component adds the positive excess of a blurred source over the local source. This approximates light returning through the film support, leaving uniform exposed fields unchanged. Red, green and blue returns have different strengths and radii. Backing sets how much of the stock’s estimated antihalation absorption to retain. Zero removes that protection. At 100%, Velvia retains strong protection while 800T and High Speed IR retain little. Radius scales both components in film coordinates. The simulation uses estimated stock properties and exposure records as wavelength proxies.

Scatter, Glow, bloom and diffusion share the original light source and can be combined. To see scatter on its own, set Glow’s halation to Off and zero bloom and diffusion. At zero Scatter amount the original optical path remains unchanged.

## Film lab

**Exposure and development.** Film exposure in stops multiplies the stock records before light scattering. A positive value gives the film more light. Push or pull acts independently after the exposure, optics and color interaction, before the stock’s density lookup. A push cannot recover missing information. For a one-stop development change the effective log10 exposure moves by approximately 0.20 + 0.17 × tanh(1.25 × x), where x is log10 exposure relative to the stock's gray reference. A push increases midtone slope and has less effect in deep shadows. A pull reverses the change. The derivative stays positive over the full range. Each stop scales stock grain strength by 2^0.20. These are adjustable estimates across film stocks. The separate Portra development setting still uses its existing curves and rating, so combining the two compounds their effects.

**Metering.** Auto develops a grainless sample of the entire current crop, up to 320 cells on its longer edge. Each cell averages up to 16 stratified samples in linear light. The lab considers source white balance, global exposure, film response, optics and development. Local lighting, lens corrections, output grading and printer lights do not feed back into the meter. All bands, native detail crops and export sizes share the reading. The effective density per stop on a negative is the layer scan slope times log10(2) divided by stock contrast. Slide film uses the opposite direction with the stock scan slope divided by log2(0.18).

**Balance and roll lock.** The brightness estimate combines the median with a mean limited to the central 80% of the distribution, allowing up to two stops of automatic correction. The color estimate emphasizes low-chroma patches away from the toe and shoulder and limits the strongest adjustment to one stop. Automatic balancing assumes a roughly neutral scene. A color cast or strongly directional lighting can be intentional. Lower the correction amount or lock one representative frame when the light should remain consistent on a roll. Lock stores three correction values in stops. Exposure and color amounts still scale the same reading on every frame.

**Printer lights.** Each point adds 1/12 of a stop to the chosen channel in the balanced image, before the scan or paper response. The underlying film densities are offset after grain formation. Direction reverses on slide stock. Switch Azure exchanges the red and blue records. With single-layer film, all three lights average to a neutral adjustment. This convention is local to Digital Film and does not predict the settings of a particular printer.

## Calibration

### Gray-card exposure reference

For a normally exposed neutral card in daylight, these Kodak publications give ranges for the red Status M density. At full Alignment, Digital Film uses the midpoint as a reference for the unmodified stock.

| Film | Published range | Target | Kodak publication |
| --- | --- | --- | --- |
| Portra 400 | 0.77–0.87 | 0.82 | [E-4050, page 3](https://kodakprofessional.com/sites/default/files/wysiwyg/pro/resources/e4050_portra_400.pdf) |
| Gold 200 | 0.85–1.05 | 0.95 | [E-7022, page 2](https://apps.kodakmoments.com/wp-content/uploads/2017/07/E7022_Gold_200.pdf) |
| Ektar 100 | 0.77–0.87 | 0.82 | [E-4046, page 3](https://business.kodakmoments.com/sites/default/files/files/products/e4046_ektar_100.pdf) |

The renderer inverts the red density lookup to find the log exposure that would produce the target, subtracts the original gray reference and divides by log10(2) to get a shift in stops. Alignment scales that shift equally across all three records before scattering. A synthetic 18% card checks the midpoint under baseline settings. Exposure changes, pushing, pulling or other film controls can move the result away from it. Other stocks have no gray-card adjustment.

This is a single exposure reference. The published intervals allow for process variation. They do not establish the full spectral response, dyes, grain or the appearance of any one scan.

### Match a film scan

Choose a JPEG or PNG scan of the same scene. The dialog requests a fresh fast preview with the current edit and any active gray-card adjustment, omitting the previous scan match, light leaks, roll end and border. The reference stays in the browser. Both images are sampled in sRGB at up to 1,600 pixels on the long edge. Only the 15 fitted output values are retained from the reference.

Pair at least three reasonably uniform areas, ideally an unclipped shadow, a midtone and a highlight. Each sample averages a square about 1% of the short edge across, at least three pixels where available. Samples always come from the original preview, even with Preview match checked. The pairs must span at least 48 of 255 brightness levels on the edit and 24 on the scan.

For each channel a constrained least-squares fit estimates the outputs at sRGB codes 0, 64, 128, 192 and 255. A weak identity prior and second-difference penalty temper changes in sparsely sampled regions. Pooled adjacent violators keep each curve nondecreasing within the output range. Monochrome edits use a common luminance-weighted curve. Mean patch error reports the mean absolute difference in channel codes on the fitted pairs before and after the proposed correction. The local preview accounts for reduced film strength. Resizing, compression and processing order can change the final result.

This is a global tone and color adjustment based on one scene. It cannot separate exposure, stock, lighting or scanner differences, recover clipped detail or reproduce arbitrary interactions between colors. The patch error describes only the selected areas.

The fitted curves operate on the developed image after lens finishing and before output encoding and presentation effects. The renderer interpolates the fitted values in display sRGB, then blends the change in linear light. Outside the display range it extends the endpoint offset to preserve headroom for 16-bit exports.

## Film library

Open **Looks** beside the film picker. Under **Curated**, choose a starting point and switch between **Current edit** and **Selected look** on your own photograph. These use the Fast preview. **Apply look** copies the settings into the editor in one undoable step. The stock, sliders and switches stay editable. Use **100%** in the editor to judge fine grain and edge detail.

| Starting point | Base film | Main changes |
| --- | --- | --- |
| Clean scan | Kodak Portra 400 | Fine, subdued grain, neutral scanning and gentle highlight compression |
| Frontier lab | Fujicolor Pro 400H | Cool daylight response, frame-by-frame lab balancing and a Frontier scan |
| Editorial film | Kodak Portra 400 | Lifted shadows, a smooth shoulder, soft scatter and a restrained Noritsu scan |
| Consumer film | Kodak Gold 200 | Brighter color, clustered 35 mm grain, automatic lab correction and minilab contrast |
| Optical print | Kodak Ektar 100 | A 7× enlargement on color paper with mild dye spread |
| Cinema negative | CineStill 800T | Tungsten response, 0.7 stop less exposure, one stop of push development and prominent light scatter |
| Vintage darkroom | Kodak Tri-X 400 | Yellow filtration, clustered grain and a warm fiber print |

Check **Keep … as the base** to try the same treatment on your selected film. In 590 nm mode the library always keeps the infrared base and current infrared channel mix for curated treatments. Film-specific controls only affect compatible stocks. A monochrome paper choice can still produce a monochrome picture.

**Save current** captures the edit in the main editor. Apply a preview before saving your version. Choose **Custom film stock** for the base emulsion, development, grain, film color response, light scatter, lab settings, calibration curves, scanning and printing. A saved automatic lab setting meters each new photograph. A roll lock carries the same three corrections across photos. **Signature look** also stores auto exposure, global light and contrast, texture, clarity, gradation, microcontrast, saturation, vibrance, highlight color, grading and HSL. Both leave camera white balance, infrared neutral point, lens corrections, crop, masks, repairs, presentation effects and export settings with the target image.

**My looks** stores named recipes on this computer across sessions. Select a look to rename it, update it from the current editor, delete it or export a JSON copy for another installation. Import asks for a name and never replaces an existing entry. The file contains only the recipe, with no source image, paths or reference photographs. Saved infrared looks apply in 590 nm mode and visible-light looks in standard film mode. Updating or deleting a look leaves edits already applied to photos intact.

## Film density in 0.26.0

These optional controls modify development before stock grain, the scanner and photographic paper. They work across negative, positive, infrared and monochrome profiles. The color control has no effect on a single record. Clean RAW, Camera, Before, zero strength and a bypassed group keep their previous rendering. With all sliders at zero the CPU and OpenCL paths use the original curve tables.

**Relative density.** Each record has its own stock curve, minimum, maximum and density at the stock’s gray reference. Portra development choices use their corresponding curves and reference exposures. On each side of gray, let t be distance from gray divided by the available density range on that side. First replace t with t + 0.006 × Midtones × t × (1 − t)². This changes separation around gray and preserves a common slope at the join.

Shadow rolloff acts on low exposures and Highlight rolloff on high exposures. These sides swap in density space for positive film. For a nonnegative rolloff r, subtract 0.0038 × r × t² from the adjusted distance. For a negative r, add 0.009 × |r| × t² × (1 − t). Both functions are monotone on [0, 1] for the entire slider range. Restore the side’s density range and sign. The graph shows the mean relative density of all records, each normalized to its original range, at 81 points from −5 through +5 EV. It plots the first three adjustments only.

**Color.** After optics and any chemical interaction, subtract each layer’s reference and neutral response from log exposure. Meter the result using 1:2:1 weights on the three records. For metering, limit each record to within 1.5 log exposure units of the strongest so a nearly missing record cannot dominate. Look up the relative density of a neutral exposure at that level on the adjusted curves. A smooth transition changes color separation from a boost near the gray reference to a reduction near the extremes, with reversed behavior at negative settings. The original neutral response stays in place. A soft limit derived from the steepest interval of the weight curve preserves increasing exposure for each record on fixed-color ramps. The scanner matrix, gamut conversion and clipping can still change the response of extreme colors.

**Microcontrast.** Use the difference of the stock’s narrow and broad optical scatter responses to isolate a band of detail. The broader response estimates local density for each layer. Positive values boost separation in middle densities and reduce it toward both ends. Negative values invert that behavior. A smooth limiter reduces the effect on hard edges. Flat fields do not change. This acts on the emulsion before adding grain, independently of the earlier lens and later print controls.

The three presets are creative adjustments. Neither the slider percentages nor the preview graph represent new laboratory measurements. Use a rendered proof to judge how cropping, resizing and print choices interact with the result.

## Emulsion structure in 0.25.0

All film stocks accept five optional controls. At 100% Grain size and zero on the other four sliders, the existing film model and seed sequence stay unchanged. Bypass returns those defaults to the renderer while preserving the slider positions in the edit. Clean RAW, Camera, Before and 0% film strength skip the simulation.

**Developed detail.** The film already has a narrow and a broad scatter response. Positive Edge detail adds a fraction of the difference between the layer and its broad response, strongest at middle densities. Negative values blend toward that response. Dye spread then blends in more of the broad response as layer density increases. It also increases the effective cloud radius by combining the original radius and a fraction of the stock blur radius in quadrature. On monochrome stocks this approximates image spread in silver. Flat, grainless areas retain the original curve.

**Grain.** Grain size divides the sampling pitch by the selected scale for grain alone. At 200% a pixel samples around a quarter as many sites and the grain spans more pixels. Size can change both the visibility and the spatial scale of grain. The film format, optical halos, scanner and paper keep their original pitch. Clumping uses a separate, spatially correlated random field shared across layers. For a normalized field z clipped to ±3 and s = 0.007 × Clumping, the gain is exp(s × z − s²). This approximately preserves mean grain power before cloud integration. Grain tone uses each developed layer’s distance from its gray density to weight fluctuations and reverses direction on positive film. The tone multiplier is limited to 0.1–1.9.

**Rendering.** Stock grain comes before scanning and printing. Absolute coordinates and padded bands keep the pattern aligned across native crops and full renders. Auto uses a faster variance estimate in reduced previews. Master negative renders native texture before resizing, so fine grain can drop out at small sizes. Use a rendered proof to judge this. Scan grain is an independent finishing effect at delivery resolution. The three 6× views compare against neutral settings for only the selected controls, holding the others fixed. Changes interact, so their absolute differences do not add up to the combined view.

These are artistic controls on a statistical model. Their percentages describe relative changes within Digital Film. They have no calibration to a measured grain size, laboratory process or individual film batch.

## Film color in 0.24.0

The new controls are optional for Portra 400, Gold 200, Pro 400H, Ektar 100, Ektachrome E100, Velvia 50 and CineStill 800T. Original and 0% Chemistry preserve the previous pipeline. Monochrome, experimental and converted-camera stocks bypass this model. Clean RAW, Camera, Before and zero film strength also bypass it.

**Spectral exposure.** Given white-balanced, linear Rec.2020 values, estimate one smooth relative reflectance. The 400–700 nm grid uses 5 nm spacing, the CIE 1931 two-degree observer and a selected illuminant. Weight the observer functions by the illuminant, normalize white luminance to one, and adapt to the Rec.2020 white using Bradford. Fit nonnegative coefficients for 21 overlapping Gaussian basis functions with a first-difference penalty. Their sum is one at each wavelength, so flat gray has a flat solution. The fit is relative to RGB sum and intensity is restored after interpolation. Negative input components are floored for this estimate.

Spectral sensitivity samples in spectral_data.py are approximate readings of manufacturer graphs, with page references beside each profile. Interpolate the log sensitivities onto the 5 nm grid, exponentiate and integrate against the selected lamp and reflectance. Normalize by the response to a diffuse white and retain each stock's original neutral gains, including 800T's deliberate balance. At intermediate Amount, blend film exposures before diffusion, halation and log conversion. Portra's legacy daylight switch selects the initial exposure model for this blend. The new estimate at 100% is independent of that switch.

The five light examples are D65, D75, standard A, FL11 and LED-B3. See the CIE [standard observer](https://cie.co.at/datatable/cie-1931-colour-matching-functions-2-degree-observer), [D65](https://cie.co.at/datatable/cie-standard-illuminant-d65), [D75](https://cie.co.at/datatable/relative-spectral-power-distributions-cie-illuminant-d75), [fluorescent lamps](https://cie.co.at/datatable/relative-spectral-power-distributions-illuminants-representing-typical-fluorescent-lamps) and [LED lamps](https://cie.co.at/datatable/relative-spectral-power-distributions-illuminants-representing-typical-led-lamps). The installer includes the data and requires no download. See THIRD-PARTY.md for attribution.

**Chemical interaction.** In a multilayer film the density in one record can depend on exposure in the others. See [Wychorski, Interimage Effects in Various Subtractive Color Materials](https://repository.rit.edu/theses/4827/). Treat the ordinary curves as a neutral wedge that already includes simultaneous development. For each donor record estimate development progress from its stock curve, scaled from zero at low exposure to one at high exposure. This accounts for descending reversal curves and for Portra development variants. For each receiving layer compute the other two records' expected progress on a neutral wedge matching the receiver's exposure, compensating for the stock's neutral balance. Subtract their actual progress and weight the two differences separately. A more active donor lowers effective receiver exposure.

For weighted sum d, the shift in effective log10 exposure is (Chemistry / 100) × d / (1 + 3 × |d|). Original exposures determine all donors simultaneously. The ordinary stock curves convert the resulting effective exposures to density, so changes taper near flat portions of each curve. The separate Interlayer effect still acts on spatial edges. Stock grain, scanner and optical print consume the resulting developed densities. Both CPU and OpenCL rendering use the same CPU exposure stage. The light fit is cached per illuminant and the 97 × 97 chromaticity lookup per stock and illuminant. The full wavelength calculation stays out of the per-pixel path.

**Limits.** One RGB triplet can correspond to many spectra. The estimate assumes one illuminant for the whole frame and smooth reflecting materials. It can miss narrow-band emitters, fluorescence, mixed lighting and clipped colors. The 800T response uses VISION3 500T data as a proxy. Pro 400H uses three effective records and omits a separate fourth layer. The inhibitor weights and compression are estimates. The interaction model does not simulate molecular diffusion. Calibration against matched negatives exposed to colored test patches at several exposure levels is still needed. A difference image measures change, not physical accuracy.

## Film effects in 0.19.0

Leak positions and roll cutoffs are measured from a chosen edge of the straightened crop. A seed derived from the source and the Pattern control fixes the leak shape across bands, zoomed details and output sizes. The cutoff uses a separate seed so **New pattern** leaves the partial frame in place.

The renderer models additional exposure in display-linear RGB after grading and highlight retention, before scan grain and output encoding. A broad veil, narrower streak and bright core contribute different amounts to each channel. Each dose d moves a channel c toward white by `max(1 - c, 0) × (1 - exp(-d))`. Monochrome uses an equal dose in all three channels. The roll end replaces the obscured area with a pale base and dye fringe or a dark base with a short transition. These are visual approximations of stray light and a partial exposure.

The border is drawn after output sharpening. A 3:2 crop uses the proportions of a 36 × 24 mm gate on a 35 mm strip, with eight rounded holes per long edge. Wide crops can show additional holes. The 120 option uses the proportions of a 56 mm opening on 61.5 mm roll film. The strip rotates for portrait images. Other crop ratios keep their composition. Markings and density use the active profile, including generic markings outside Film mode. Type, arrows and bars are decorative approximations. Some stock and format combinations are creative interpretations.

At Full size the original crop remains at native resolution. At fixed sizes the app calculates the largest inner photo that fits before rendering. The frame uses the same sRGB or 16-bit ProPhoto RGB encoding as its photo. Detail, the 6× effects difference, local editing and AI region coordinates use the inner photograph. The export proof includes the complete strip and any outer platform margins.

## Studio light color in 0.18.0

Each lamp has a relative temperature and an optional gel. The existing Planckian white-point approximation supplies XYZ values converted to the processing primaries. Each channel is divided by its 5600 K reference and the result is normalized for constant luminance on a gray surface. A lower value warms the light. Global white balance is independent.

The hue wheel defines an sRGB swatch converted to linear light in the same primaries. Peak transmission is one with a 2.5% leakage floor. Gel strength scales the optical density in each channel, and a common multiplier partially compensates for light loss, capped at 1.85×. These are creative approximations. The app has no measured gel spectra, depth map, material model or means of recovering reflectance from the original lighting.

The original scalar Studio gain controls total exposure. Each light gets a share of that exposure derived from the preset’s neutral fill, directional key, additive rim lift, subject feather, intensity and highlight rolloff. The renderer sums the two colored contributions and remaining neutral share in linear light. Multiplying each recorded color channel by its corresponding illumination preserves black and lets the same gel affect differently colored patches differently. Neutral settings skip this calculation.

Visible-light rendering applies these colors in linear Rec.2020 before film development. On 590 nm input, the exposure and noise floor keep their original common gain. Color is deferred until after false-color reconstruction in linear sRGB. A full-strength monochrome IR stock receives only a luminance change.

## Local editing in 0.9.0

### Masks

The mask stack evaluates up to eight shapes against a common input after global exposure and before film development. Radial distance uses pixel coordinates rotated around the center, then normalized independently along each local axis. Linear gradients use the signed projection onto the line between their endpoints. Feathering uses a smooth cubic transition. Inverting a shape preserves the selected brightness interval.

Brightness limits use scene luminance after an sRGB transfer. Their 0–100 scale is a guide to pre-development brightness, so the final scan can look lighter or darker. The bounds taper outward by the Softness value. The overlay shows the shape multiplied by this brightness weight. Outside exposure uses the complementary shape with the same brightness limits. The 6× preview removes only the chosen mask.

Exposure and local tonal changes add in stops, bounded to ±8 EV across masks. Clarity uses a shared guided detail signal with extra overlap in the render bands. Warmth and tint adjust channel gains normalized on gray. Saturation scales differences from luminance. Local color changes in 590 nm mode follow false-color reconstruction to preserve the calibrated sensor ratios. Local exposure also scales the IR noise floor.

Cropping reprojects mask centers, axes and endpoints from the previous crop through the straightened canvas. Rotation and length calculations take place in pixels. A mask may extend beyond the new crop. Mask changes have no effect on stored source pixels, reference metering or random seeds.

### Optics

The original corner gain remains the default. Roundness blends it toward frame-shaped or circular falloff. Midpoint shifts the transition and Feather redistributes gain across it. At maximum Protection the strongest positive optical correction is halved in stops. The independent output vignette follows the finished crop after color and print toning, before highlight retention and scan grain.

Visible-light cleanup works in linear Rec.2020. Defringing tests for a narrow purple or green chroma peak at a luminance edge. Broad regions of color should remain unaffected. Cut glare removes an estimated neutral veil from shadows and midtones, tapering toward highlights. Both are approximations. Inspect fine colored edges at 100%. Neither can restore a blocked corner or resolve detail lost to flare. Both stay off on converted 590 nm files.

### Point curve and warnings

The point editor uses an ordered, monotone cubic Hermite curve in square-root luminance after the print controls. Up to twelve points include both endpoints. A raised black level contributes a neutral floor. A positive linear extension preserves separation above the white endpoint. Identity curves bypass the extra processing. The print response graph includes both stages. Clipping estimates mark values at or below zero and above one in the target primaries after grain, before encoding, excluding export margins.

## Color in 0.8.0

### Selective color and three-way grading

After the print curve, the mixer and grading wheels share an OKLab conversion of the extended linear sRGB image. Signed cube roots preserve out-of-gamut values. Eight hue ranges blend smoothly into their neighbors, including across the red boundary. The picker, range preview and HSL controls all use the pre-grade color so a hue shift cannot move a pixel into another adjustment during the same pass. The mixer fades out near gray to avoid amplifying chroma noise.

The three wheels add color according to the original perceptual lightness. Balance shifts the tonal boundaries and Overlap changes their softness. The tint tapers to zero at black and white. Global vibrance, saturation and optional monochrome print toning follow. Neutral mixer and wheel settings skip the conversion entirely.

### Highlight color retention

Before scan grain, the renderer measures the brightest linear channel in the selected export space. The shoulder starts at 0.62 for clean rendering, 0.58 for a negative and 0.68 for a reversal stock, interpolated at partial film strength. These are creative settings. Compression scales all channel differences together and adds a neutral offset as the peak approaches white. The effect fades out near neutral and 0% bypasses it entirely.

The clipping overlay measures channels above 1.0 after scan grain and before encoding. It estimates clipping for the current preview area and resolution. Final resizing, grain sampling and file encoding can change the count. This tool works with color still present in the rendering pipeline and cannot reconstruct a clipped sensor record.

## Darkroom in 0.6.0

The new controls are creative models. Their values describe this renderer, without implying measurements of paper, filters, lens coatings or a particular emulsion. A neutral edit bypasses them and preserves the earlier stock response.

### Reflected and scattered light

The film path works on linear exposure records after sensor and infrared reconstruction but before density, print rendering and grain. The Stock option retains the stock's original two-radius halation and strength scaling. Off removes that reflection. Custom replaces it. A soft threshold starts at 0.18 times two raised to the selected EV. Light spreads at 32% and 100% of the specified outer radius, weighted 65% and 35%. Only positive spill into darker neighbors is added. Warmth progressively reduces green and blue spill. Silver records stay neutral. The Custom amount stays independent of the additional Stock boost at high film strength.

Bloom spreads a neutral veil from highlights above 0.54 linear exposure with a nominal 96 µm radius. Diffusion mixes up to 30% of a 28 µm blur into each record, including midtones. All three paths read the same unmodified source so one effect cannot trigger another. Radii follow film scale and the rendered long edge. Small radii use a Gaussian. Larger custom kernels use three centered box passes of matched variance. The overlap around each crop and render band includes the widest active kernel and subsequent development filters.

### Print response

After the camera, film or infrared look and tone controls, two monotone rational quadratic segments meet at 18% gray with a shared midtone slope. They operate on square-root luminance. The black and white controls set the endpoints, while toe and shoulder shape the slopes. A cached curve extends through two stops above display white, with a linear continuation in square-root space. A common gain preserves channel ratios. Fade adds a neutral floor below middle gray. Vibrance and saturation follow. The graph samples this same function at 65 neutral values. It cannot show gamut clipping or recover sensor values lost earlier in the pipeline.

### Monochrome

Yellow, orange, red, green and blue filters multiply the selected silver stock's sensitivity weights by approximate linear Rec.2020 transmissions raised to the chosen strength. Optional compensation rescales those weights to keep the stock's response to a neutral patch constant. The model cannot distinguish spectra with the same RGB values. Only Tri-X, HP5 Plus and Delta 3200 accept these filters. Warm and selenium tones apply a luminance-balanced cast before scan grain. On a neutral print the masks are Y(1−Y)² and Y(1−Y)⁴ respectively. The latter concentrates the change in the denser shadows.

### Checking changes

The preview compares two renders at the same size, coordinates and random seed. The reference restores one group's default settings while retaining all other adjustments. Glow returns to Stock with zero bloom and diffusion. Print returns to the identity curve. B&W drops the filter and print tint. The diagnostic computes six times the absolute sRGB code difference per channel, clamped to 255 before JPEG encoding. It shows magnitude, including downstream changes such as exposure-dependent grain. It does not indicate the direction of a change. The separate hold-to-solo buttons keep one glow component and suppress the other two. These preview commands are excluded from the edit snapshot, transfer and export.

## Tonal and spatial controls in 0.5.0

**Gradation** operates on square-root luminance after the film or camera response, before global contrast and color adjustments. Two smooth segments meet at 18% linear gray. Each segment maps a fractional lightness t to t − k sin(2πt)/(2π), where k is 0.0045 times the signed slider value. The minimum slope on a neutral ramp is 0.55. Increasing the slider allocates more separation around the middle of each segment, at the expense of separation at the ends. The same gain applies to all channels, with a taper near gamut limits. A curve can make captured differences easier to see. It cannot restore clipped values or add captured dynamic range.

**Contrast** uses a separate cubic adjustment of square-root luminance with the same gray pivot. Texture, clarity and microcontrast measure variations on the source before grain synthesis. A guided filter separates fine detail from broad local contrast. Microcontrast measures an intermediate scale after smoothing, attenuating the response both near the measured noise floor and at strong edges. The detail signal adjusts developed lightness before the contrast curve. The independent scan grain follows the tone and color controls. Filter radii follow render size. Preview downsampling removes some spatial frequencies, so check a native 100% view for fine detail.

**Lens references.** The [Summicron-R 50 mm f/2 examples](https://dearsusans.wordpress.com/2014/01/02/191-leica-summicron-r-502-the-perfect-50-for-the-sony-a7r/) and [Planar 50 mm f/1.4 C/Y aperture series](https://www.flickr.com/photos/96189377%40N08/albums/72157659736095202) inform two interpretations. The Planar starting point draws on stopped-down detail. The slider values are subjective. Different subjects, lighting and processing prevent measuring a lens transfer function from these photographs. The controls leave focus, bokeh, field curvature and aberrations as captured.

**Framing.** Save a normalized rectangle relative to the full straightened canvas. A fixed aspect ratio resolves to an integer multiple of its two terms within that rectangle. With zero rotation the crop is a direct slice. With rotation the renderer samples only the crop in the same transform used for leveling. Keep the original metering and anchor vignette correction to the uncropped canvas. Reproject subject centers and IR samples after framing changes. Export sizes and sharing margins apply to the result.

**Multiple photos.** Store an in-memory snapshot of editor settings. Validate browser IDs against the active folder and opened photos, then register the requested files without decoding whole RAFs. Resolve per-image defaults at render time. A single undo record tracks which recipients are unchanged since the transfer. Set export uses the regular single-photo export one photo at a time, so it can stop between photos. Files already written cannot be undone by reversing a paste.

## Browsing and editing in 0.4.0

### Browser and camera color

The system folder chooser supplies the directory. Only supported files directly in it are listed. The browser requests opaque photo IDs and has no endpoint that accepts a directory path from a webpage. Browsing is read-only. A RAF thumbnail request first looks for an EXIF thumbnail. The large preview comes from the JPEG range in the RAF header, with EXIF orientation and color management. A missing preview falls back to a reduced RAW decode where possible. RAW inspection uses the editor's standard clean conversion. A 100% crop uses sensor resolution even when the editor has a smaller export size selected.

The Camera option in the editor estimates a global response for this photo. The reference is the oriented camera rendering converted to sRGB. The fit uses a default 800 px clean conversion, center-cropped for alignment if aspect ratios differ. Smoothed per-channel percentile curves match tone without copying edges from the camera JPEG. A regularized color matrix fits residual color differences with lower weight for outliers. The fit is cached while this source frame is loaded. Exposure, white balance and local lighting work on the original image before the fitted response. Vibrance and saturation follow it.

Camera color is approximate. Many combinations of simulation, lighting, white balance and camera settings can produce similar previews. A fitted transform cannot recover the underlying Fuji recipe or reproduce local sharpening, distortion correction and clipped detail. It is applied to the original RAW data at the requested export size. The camera JPEG supplies no output texture. Clean RAW and Camera both bypass stock and scan grain.

### Straightening and local exposure

The alignment tool uses an unedited overview up to 3200 px so freehand rotation, grid and pan remain interactive. Zoom magnifies this overview. Use the 100% inspector to check native detail. For a rotation of a degrees, the center crop divides both original dimensions by cos(a) + max(width/height, height/width) × abs(sin(a)), rounding inward. Applying a new angle always starts from the original linear camera samples. Tiled bicubic interpolation uses floating point and returns 16-bit RGB. This happens before the film response and simulated grain. Only one rotated frame is cached. Zero degrees bypasses interpolation.

Vignette is a manual approximation to smooth radial lens falloff. It leaves the optical center alone and sets the corner gain in stops, from −2 to +3. It can reveal noise in dark corners and cannot recover pixels hidden by a lens barrel. Subject light uses an ellipse with independent horizontal and vertical radii in the straightened photo. The feather extends inward from the outline and blends in stops. A dashed inner oval shows where full subject exposure begins. A zero feather still smooths the edge over about one pixel. The two gains multiply in linear light before film development, with an equivalent adjustment to the IR ratio noise floor. All coordinates exclude sharing margins.

### Sharing sizes

The renderer computes grain and film effects at the intended photo size. Any margins are added last, after sRGB encoding. The Instagram feed preset follows the [Instagram photo resolution guide](https://help.instagram.com/1631821640426723). The Flickr presets follow the [display sizes for each plan](https://www.flickrhelp.com/hc/en-us/articles/4404079715220-Download-permissions). The [500px guidance](https://support.500px.com/hc/en-us/articles/115003062873-Color-Management-Basics) specifies the short side. The vertical Pin follows [Pinterest's 2:3 recommendation](https://help.pinterest.com/en/business/article/promoted-pins-overview). Stories and Facebook use practical sharing targets. Sites may resize or recompress uploads, and no preset guarantees a file size in bytes.

## Color and development in 0.3.0

### Color crossover

At **0%**, the scan compensates each film layer separately as in 0.2.0. At **100%**, one slope applies to all three records. Differences between the layer curves then show up as shifts in color balance with brightness. Try it on a gray surface that crosses from shadow to sunlight. On Portra 400 a neutral test patch two stops below middle gray goes warmer, and one two stops above goes cooler. The result varies with the stock.

For negatives the starting values are the three scan gammas. For slides they are the three density spans between clear film and the stock's gray reference. The shared slope is their weighted mean, using linear sRGB luminance weights passed through the stock's scanner matrix and normalized to sum to one. For Portra 400 the shared value is about 0.54934. The slider interpolates the reciprocal slopes. **200%** doubles the change in scan gain. Middle gray stays anchored and slides retain a limit at clear film. This models a scanner or print choice after development. The original film curves, grain realization and intentional scanner tints remain in place. Single-record stocks bypass this step.

### Portra 400 development

Rating at EI 800 halves the virtual film exposure. EI 200 doubles it. The scanner balances each rating at its own middle gray. **Normal** at each EI makes it possible to isolate a development change from an exposure change. Exposure in the Light tab still applies independently.

**Push +1** adds the per-channel difference between normal and one-stop push density curves from the older 400UC in [Kodak E-190, p. 13](https://125px.com/docs/unsorted/kodak/e190-1.pdf#page=13) to the modern Portra baseline. The offset at the first sample is removed to preserve the base. **Pull −1** reverses those differences as an estimate. Neither is calibrated to a paired set of modern Portra negatives. This leaves the stock grain model in place and omits changes in fog, developer temperature and processing time.

### Optional daylight response

The standard Portra color matrix remains the default. **Daylight spectral model** uses a precomputed table of estimated film exposures. For each normalized linear Rec.2020 color on a 1/96 grid, the offline calculation fits a smooth, nonnegative combination of 41 Gaussian functions. It integrates the result against the sensitivity curves from [Kodak E-4050, p. 4](https://kodakprofessional.com/sites/default/files/2025-07/e4050.pdf#page=4) under [D65](https://cie.co.at/datatable/cie-standard-illuminant-d65), using the [CIE 1931 2° observer](https://cie.co.at/datatable/cie-1931-colour-matching-functions-2-degree-observer) for the color fit. The 1 nm integration grid spans 380 to 780 nm. The editor looks up the normalized color with bilinear interpolation and restores the intensity before development.

Many spectra can produce the same RGB value. Mixed light, neon and saturated LEDs can depart substantially from the daylight assumption. The [offline generator](tools/build_portra_table.py) documents how to rebuild `portra_d65.npy`. The editor loads the table only when this option is active.

### Render checks

On a 51 MP GFX 50R frame, the Shared slope and Combined + grain full renders matched the trial's uncompressed 8-bit results exactly. Native detail crops were checked for nine trial settings. Auto and Full produced identical full-resolution output for a GFX 50R 16-bit render and for an X-E1 590 nm Aerochrome River 8-bit render with the new controls active. The largest difference in the extra 16-bit corner crop checks was one code value.

## Emulsion and development in 0.2.0

**Auto** is the editor default. The original programmatic defaults remain available to scripts that omit these controls. The 0.1.0 examples farther down use **Original**, **645** and **Interlayer effect** off unless stated otherwise.

### Three-speed grain

Each color record has three statistical populations. A monochrome stock uses one record with three populations. The model follows the broad architecture described in [Kodak’s Essential Reference Guide for Filmmakers, p. 31](https://www.kodak.com/content/products-brochures/Film/kodak-essential-reference-guide-for-filmmakers.pdf). The fitted density curve still sets the mean. For density fraction p above base, set u = p for a negative or 1 − p for a slide. The three response fractions are 1 − (1 − u)³, 3u² − 2u³ and u³. Complement them on slides. Their average is p at every exposure.

Each population contributes an independent noise field. Its standard deviation follows the square root of the binomial variance factor q(1 − q), using a normal approximation. The fast, medium and slow populations use relative amplitudes of 1.40, 1.00, 0.78 and relative cloud radii of 1.60, 1.00, 0.65. Their summed variance is normalized at unit density above base before spatial integration. These are illustrative ratios shared across profiles. The absolute scale comes from the selected stock. The effect is a shift in texture from coarser shadows to finer highlights. No proprietary layer formulas or individual crystal reactions were measured.

**Auto** combines the three variances after estimating cloud attenuation for thumbnails, Fast and Fit. A single cached set of fields avoids nine spatial filters per color preview. The shortcut loses the exact spatial pattern. **Full** evaluates all the fields even on those small grids. Both use the same full model at 100% and on export. Small grids integrate over larger film areas. Choose **Full size** and **100%** to judge the native texture. Exports with three-speed stock grain include `-ThreeSpeed`.

### Enlargement and color interaction

**Film scale** assigns 56,000 µm (645) or 36,000 µm (35 mm) to the long edge at the selected resolution. Changing to 35 mm increases the enlargement factor by 56/36, about 1.56. It changes the footprint of stock grain, optical softening, adjacency and any halation. It preserves framing and aspect ratio. This is a scale convention, so a 4∶3 frame stays 4∶3. The RAF decoder, 590 nm noise cleanup and independent Scan grain stay on their own grids. The 35 mm setting adds `-35mm` to the filename.

**Interlayer effect** approximates one spatial aspect of development inhibition in color stocks. [Fuji Photo Film researchers describe the different mechanisms for negative and reversal films](https://www.imaging.org/common/uploaded%20files/pdfs/Papers/1997/IST-0-4/62.pdf). Here each layer already has a high-frequency density residual relative to its wider blur. Normalize those residuals by negative gamma or the slide’s gray-to-base density. For each record, redirect up to 18% of its existing edge response toward the average of the two other normalized residuals. The correction is limited to ±0.025 density units and tapered by 4p(1 − p) in the receiving layer. This uses the existing filters and preserves uniform patches. The constants are estimates. No chemical diffusion or concentration over time is solved. This effect starts off, acts before grain and adds `-Interlayer` on color stocks. Monochrome ignores it. Both film settings are bypassed at zero Film strength and in Before.

### Checking the tradeoff

Start with a 100% crop of foliage against sky, or a neon sign against dark pavement. Compare Original and Auto with Stock grain at 100% and Scan grain off. Compare film scales at a fixed emulsion setting. Turn both grain layers off before comparing the interlayer effect, so the texture cannot mask a small color difference. Check a second time at the intended output size. A visible difference at high magnification alone may have little value for a small export.

## Two grain controls

For the look of an orange-filter slide, start with **590 nm IR → Aerochrome 1443 → River · Film scan** at 100% film strength, automatic IR balance and 100% **Stock grain**. Open **Grain** and select **Aerochrome**. At **Full size** and **100%** view, compare a patch of sky with nearby branches by switching **Scan grain** on and off. If the sky looks too busy, lower Amount before changing Size.

**Stock grain** varies the emulsion response during development. **Scan grain** adds visible texture after color grading. It starts off to preserve earlier renders, works with any stock and remains available at 0% film strength. Either layer can be used on its own. **Before** bypasses both. Clicking any preset turns Scan grain on. The controls and pattern number follow each photo during the editing session.

| Preset | Amount | Size | Roughness | Color grain |
| --- | ---: | ---: | ---: | ---: |
| Fine | 60% | 70% | 30% | 10% |
| Aerochrome | 100% | 100% | 50% | 20% |
| Coarse | 125% | 155% | 65% | 25% |

**Amount** controls the overall fluctuation. **Size** changes its spatial spread. **Roughness** groups stronger and weaker patches without a large change in average energy. **Color grain** controls two smoother opponent-color fields. It has no effect on fully monochrome stocks at full strength or images with saturation at −100%. **New pattern** changes the seed. Enter the previous number to reproduce an arrangement on the same image at the same resolution.

### What the reference tells us

I measured four clear sky patches in a 1,024 × 657 orange-filter Aerochrome WebP. Most of the fine variation was shared across RGB channels. The preset therefore favors brightness variation with a smaller color component. The film, scanner, resizing and compression all contribute to that texture. Their individual contributions and the original dimensions of the scan are unknown.

The comparison uses a 1,024 px long-edge River export of an X-E1 lake photograph with Stock grain at 100%, saved as sRGB JPEG at quality 95. For each patch I removed a Gaussian blur with a 1.6 px standard deviation from each 8-bit RGB channel, combined the residuals with weights 0.2126, 0.7152 and 0.0722, then measured the standard deviation. Coordinates count from the upper left.

| Patch | Fine brightness variation on the 0–255 scale |
| --- | ---: |
| Film at (510, 5), 125 × 116 px | 7.27 |
| Film at (640, 6), 125 × 105 px | 7.09 |
| Film at (775, 5), 125 × 93 px | 5.92 |
| Film at (202, 103), 98 × 54 px | 7.70 |
| River at (233, 60), 138 × 84 px, stock alone | 1.94 |
| River at the same location with Aerochrome scan grain | 7.44 |

This comparison checks one aspect of the apparent texture at a particular output size. The sky, scene, optics and capture process differ. A close reading here does not establish physical grain size or stock identity.

### How the scan layer is rendered

A separate pseudorandom field is indexed by photo, pattern and pixel coordinates. Neighboring bands and native crops share enough extra pixels at each edge for the smoothing kernels. The process scales a fine brightness field with a broader field of local variations, then adds the optional color fields. Brightness amplitude tapers in deep shadows and bright highlights. A symmetric limit in each channel protects black, white and highly saturated colors. This operation follows saturation and precedes encoding to sRGB or ProPhoto RGB.

Changing output dimensions regenerates the grain at that size. **Fast** and **Fit** estimate how much texture would survive reduction. **100%** renders the selected export grid directly. JPEG compression can change the appearance of fine grain. The two layers are combined in the finished JPEG or 16-bit TIFF. Active exports include the amount in the filename, for example `-Scan100`. The TIFF image description also records the size, roughness, color and pattern settings.

### Checks for this build

The grain controls were exercised on an X-E1 RAF in Chromium, including Before, reset, per-photo settings, the comparison grid and JPEG and TIFF exports. The seven IR looks on an X-E1 RAF and the 19 standard stocks on a GFX 50R RAF were rendered with the scan layer off and on at 300% film strength in both 8-bit and 16-bit output paths. For the three full-size X-E1 River renders, five native regions per frame matched their corresponding full-frame pixels before JPEG encoding. The automated tests in this folder also cover grain scale, roughness, color, extremes, neutral output, crop alignment and repeatability. Run them from this folder with the installed packages using python -m unittest discover -v. Checks used Linux. Windows startup and Capture One import remain unverified.

## 590 nm infrared

For the converted Fujifilm X-E1, open the original RAF. **590 nm IR** starts with Aerochrome 1443. The editor recognizes this particular camera model by its RAF header. It assumes that your X-E1 has the Super Color conversion. A RAF header cannot identify an aftermarket filter. Choose **Film** for an unconverted X-E1, or select **590 nm IR** manually for another converted Fujifilm body.

The two command files in this section apply only to the source checkout. **Compare 590nm Sample.cmd** finds the first X-E1 RAF by filename in the sample folder. Dropping a RAF on the launcher overrides the automatic choice. It renders a comparison sheet and a 2,000 px Aerochrome JPEG in **Developed** beside the RAF. It uses the default settings, independent of any open editor window. **Start Digital Film.cmd** opens the interactive editor. The first run of either launcher installs the same local dependencies.

### Aerochrome on the 590 nm X-E1

Leave **Orange 16 · Balanced** at 100% for the daylight starting point. The small menu under **Aerochrome 1443** changes the simulated taking filter. Use **Yellow 15 · Magenta** for cool pinks and a blue-violet sky, or **Orange 21 · Scarlet** for redder trees against cyan. **Previous X-E1 look** recalls the earlier rendering, including its tone response. The menu appears only for X-E1 RAW files with this IR stock. Switching stock preserves the choice for that photo. Reset all returns it to Orange 16. New frames open at Orange 16. JPEG and TIFF filenames include the selected look when film is active.

The numbers refer to the filters used by film photographers. The digital variants work with the internal Super Color conversion alone. They approximate the appearance of photographs made through those filters. Do not add a second filter to reproduce the comparison. The physical filter in the camera limits which wavelengths reach the sensor.

#### Personal references

Open an X-E1 RAF, choose **Aerochrome 1443** in **590 nm IR**, then use the menu directly below the stock name. Orange 16 is still the default. **River** and **Garden** are two additional choices for the same camera. Each photo remembers the selection in the current session. The sample launcher uses Orange 16.

**River** draws on a reference scan of Aerochrome taken with an orange filter. The exact filter number, film processing, exposure and scan settings are unknown. The reference has clean blue sky, blue water, bright little clouds and both deep red and pink vegetation. This version favors brighter blue skies, cooler reflections, and cloud highlights close to white. The stock texture is moderate by default. Enable the Aerochrome scan grain preset for stronger texture like the reference.

**Garden** draws on a digitally edited infrared garden photograph. It keeps a turquoise sky, lighter pink foliage and a smoother texture. It is a creative interpretation. The source photo was left unchanged.

The new looks adjust relative layer exposure using brightness and the local camera-channel ratios. Noise reduction smooths low-signal ratios in smooth blue areas while retaining sharp edges. River also reduces red contamination in strong blues and lifts bright neutrals in the scan. The same formulas apply throughout every photo, including water and reflected colors. No particular tree, surface or sky location is hard-coded.

I compared medians of clear sky patches in the supplied sRGB files and in the 1,500 px X-E1 preview JPEGs. Four patches in the film scan were at approximately 204–206° HSV hue and the edit's sky was around 183–187°. The same clear patches in two digital frames were about 215° with Orange 16, 204–205° with River and 186° with Garden. Those are hue samples from different scenes. They say little about absolute accuracy or how other light or vegetation will respond. The film scan contains dark distant conifers and vivid pale green near the riverbank, both of which lack a known counterpart in the test RAFs.

The reference photographs are excluded from this project. The renderer uses model coefficients and the current input frame.

#### Original Orange 16 tuning

The earlier rendering often gave a similar red to sun and shade. I used the E-6 filter tests in [Rob Walwyn’s Aerochrome guide](https://www.robwalwyn.com/aerochrome) as the main color reference. The orange #16 frame in his polarizer comparison shows a deep red hedge with pink sunlit tips. [EM’s pond photograph](https://emulsive.org/reviews/film-reviews/kodak-film-reviews/kodak-aerochrome-iii-infrared-film-1443) shows a much more violet body of water below a mixed crimson and pink canopy, on 120 Aerochrome III 1443 with a #21 filter. Filter choice, processing and scanning each change the result. An entire sky turning white in one exposure is a poor target for cloud detail in another.

The new model uses the relative strength of the infrared signal and local exposure to vary the three layer exposures. A smooth transition from shaded to bright foliage provides deeper reds and lighter pinks. A separate response for low-chroma surfaces gives dark reflections more blue and brings white clouds closer to neutral. The scan reduces green and blue leakage in red-dominant midtones, tapering off as the positive gets brighter. The Kodak AR-5 curves and grain model stay in place. E-6 scans guide the appearance, with no claim to reproduce E-6 chemistry or the exact spectra of the filters.

#### Checking the match

I sampled foliage in daylight shots before and after the change. These figures summarize the JPEG colors in selected regions. Each pair gives median HSV hue in degrees and saturation in percent. A hue near 360° is red, the same as 0°. Moving from 360° toward 330° shifts red toward pink.

| Foliage sample | Midtone H / S | Bright H / S |
| --- | --- | --- |
| Walwyn, #16 test hedge | 350° / 94% | 338° / 52% |
| EM, #21 pond canopy | 347° / 92% | 340° / 80% |
| X-E1, previous, three daylight frames | 359–0° / 71–72% | 353–354° / 62–65% |
| X-E1, Orange 16, same frames | 350° / 85–86% | 341–342° / 60–65% |

The reference sample boxes, as fractions of the frame from the top left in left, top, right, bottom order, were (0.395, 0.375, 0.98, 0.51) on the hedge and (0.07, 0.16, 0.985, 0.455) on the pond. The X-E1 samples came from the wooded bank (0.035, 0.68, 0.654, 0.79), tree canopy (0.21, 0.36, 0.91, 0.60) and distant trees (0.08, 0.60, 0.955, 0.694) in the 1,500 px previews. I used the same regions for the two digital passes. Within each box I kept hues within −55° to +18° of red with HSV saturation over 30%. Midtones have HSV value from 40% to below 75%, and bright pixels have value of 75% or more. Red wraps around zero, so the median uses signed angles relative to red.

The foliage hue is closer. Midtone saturation is still lower than in both references. The three digital frames were taken under similar light in one location. These are comparisons across different scenes and scans, so they cannot measure overall fidelity, establish a color error for the camera, or predict how another conversion will behave. The focal point, exposure and polarizer can all change how water and sky look.

Use Full size and 100% view together to inspect the original pixel grid.

### Balancing an infrared frame

1. Start at 100% strength with automatic IR balance. Look at sky, foliage and masonry together. If a normally gray area looks colorful, click **Pick neutral** and select a sunlit gray or white patch with detail. Avoid clipped highlights. The same patch is sampled in the original frame regardless of zoom. A leaf used as a reference can neutralize the very reds you want. **Auto** clears the sample.
2. Adjust Light for the entire exposure. **IR exposure** biases the infrared record. Move left if foliage loses texture, or right to brighten its contribution. **IR separation** sets the strength of the color split or the light/dark separation in the monochrome profile. With poor separation try the monochrome profile first. More separation also magnifies sensor noise.
3. For Aerochrome, **Red / yellow** shifts infrared-rich areas from crimson through orange toward yellow. The last control changes with the chosen palette and disappears for monochrome. It keeps its value as you compare stocks. Double-click a slider for its default. In IR mode the Temperature and Tint controls grade the final image with a 6,500 K reference. They have no role in estimating infrared reflectance.
4. Compare shows the balanced camera channels and all seven IR interpretations. **Before** shows the balanced channels before record separation, film response and grain. At 0% strength any enabled Scan grain stays active. This is a developed camera-space preview. It can differ considerably from the embedded Fuji JPEG. The neutral pick, basic detail corrections, tone and final color still apply. A TIFF encodes a developed image, so return to the RAF to change the spectral mapping.

| Profile | What to look for |
| --- | --- |
| Aerochrome 1443 | Crimson foliage with pink highlights and blue water. Orange 16 is the new X-E1 default. |
| Rose Chrome | A softer slide with pink foliage and a lighter cyan sky. |
| Goldie | Golden leaves with cobalt sky. |
| White Woods | Silvery vegetation that retains a blue sky. |
| Violet Shift | Purple vegetation and a warm sky. |
| Sea Glass | Mint greens with copper in the sky and reflections. |
| High Speed IR | Silver monochrome with a soft halo around bright foliage. |

### What the 590 nm file can tell us

Kodak Aerochrome III 1443 with a yellow filter records near-infrared, visible red and visible green in separate layers. On the projected slide these become red, green and blue respectively. The LifePixel Super Color filter reaches 50% transmission around 590 nm. It transmits substantial visible red and near-IR, losing much of the original green information. All three X-Trans color filters have overlapping responses. A single RAF cannot recover three independent ideal band measurements. Materials with similar ratios such as sky and certain rocks may pick up similar colors.

The IR path asks LibRaw for a linear, unity-gain, camera-space demosaic. It bypasses the daylight color matrix and visible-light white balance used for the GFX. The X-E1 3:2 frame includes one more photosite on each side when LibRaw reports a width of 4,894. The app keeps the other aspect ratios and applies camera orientation. It anchors the grain pattern to samples from the original mosaic. Interpolation can vary slightly between parallel decodes.

**X-E1 daylight** uses the consistency of sunlit cloud highlights across three lake photographs made with the same 590 nm conversion. The X-E1 starts with red, green and blue gains of about 0.419, 1.000 and 2.732. It measures the brightest 2% of valid red samples and lets their median channel ratios nudge the balance if they agree with the daylight reference and have little scatter. The correction is bounded, so a frame dominated by leaves will retain the same starting point as one filled with sky. The automatic setting is best for daylight with the internal 590 nm filter alone. Under unusual light or with another filter, try **Pick neutral**.

Cloud undersides in the samples also reflect some infrared light. Color separation starts more gradually on the infrared side of neutral to avoid pink patches in cloud shadows, with a faster response on the blue-sky side. At larger sizes, the X-E1 noise reduction also smooths the color ratios in low-detail areas. In the Aerochrome profile the infrared-rich colors shift slightly with brightness, with crimson shadows and rosier sunlit leaves. Dark, low-saturation areas pick up some blue in the slide. These adjustments depend on channel ratios and brightness across the whole image. There are no fixed masks, file-specific edits or position-dependent corrections.

On other cameras automatic balance estimates a neutral one third of the way from the 5th to 95th percentile of the log blue/red ratio. Green balance uses samples near that pivot. This deliberately favors subjects with both visible-rich and IR-rich areas. 

The low-separation note appears when the span falls below 0.32 stops or usable data is scarce. A spot measurement takes medians from a small square, excluding clipped and near-black pixels. Inadequate patches fall back to automatic balance. Metering uses a fixed full-frame reference so sampling another point keeps the exposure control stable.

Blue-filtered sites serve as the NIR-heavy anchor. A log ratio against red captures the main color contrast. A second difference between green and the shared signal modifies the two estimated visible records. Weak and extreme ratios are compressed. The floor follows exposure, so moving the exposure slider preserves channel separation. The model also smooths these differences at high resolution if noise reduction is on. No object masks or visible-light leaf detector are used here.

The 1443 rendering uses approximate AR-5 characteristic curves, per-layer gray references and 0.023 RMS granularity at a 48 µm aperture. A two-scale blur and acutance model approximates the published modulation transfer. Log exposure compression and scanner color mixing are aesthetic choices. The default virtual film width is 56 mm for consistent grain scale across cameras. Rose Chrome adapts the slide response, the other color options use a color-negative response and High Speed IR uses the HIE model. The X-E1 coefficients are an empirical daylight fit from three photographs taken under similar conditions. A measured spectral response and a matched physical slide were unavailable.

### Test material and references

- [Kodak AS-77](https://125px.com/docs/unsorted/kodak/EN_ti2562.pdf), especially the color formation diagram, granularity on page 4 and curves on page 10.
- [LifePixel Super Color filter](https://www.lifepixel.com/infrared-photography-primer/ch4-internal-filters-for-modified-cameras-super-color-infrared-filter) and [Fujifilm X-E1 manual](https://dl.fujifilm-x.com/support/manual/x/fujifilm_xe1_manual_en.pdf).
- Mica (paperdigits), [Flora from space](https://discuss.pixls.us/t/flora-from-space/18811), Fujifilm X-T20 with a 590 nm conversion. Early testing used this RAF under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). The software archive contains no sample photographs.
- [raw.pixls.us](https://raw.pixls.us/) X-E1 entry 3098, a 12-bit RAF used to check decoding and sizing. This ordinary capture cannot validate the converted camera's color.
- The current X-E1 daylight tune used three original 590 nm RAFs at ISO 200. All three produced full-size Aerochrome JPEGs and the seven-look comparison. The 12 spot checks of native 100% view agreed with the corresponding uncompressed render pixels. No private RAW data is included in the Windows package.
- The editor and the comparison routine were tested with the pinned packages on Linux. Both cameras produced full-size 16-bit TIFFs. Four independently rendered crops on each matched their corresponding TIFF pixels. All seven profiles passed JPEG, TIFF and overlapping crop checks. Windows launch and Capture One import still need a Windows test.

## Light, color and detail

Open a visible-light RAF and start with the camera balance. Use **Light** for exposure and tone, **Color** for white balance, vibrance, saturation and crossover. Sharpening and noise reduction remain accessible on either tab. Changes stay with each open photo until the page closes or reloads. **Reset all** retains the chosen film.

### White balance

Temperature runs from 2,000 to 12,000 K in 50 K steps. The initial number is estimated from the RAW gains and camera matrix. The renderer projects the inferred white onto a Planckian locus in CIE 1960 u,v. The same illuminant can read differently in other editors, especially under mixed light. The camera's actual multipliers remain in the decode. The estimated number only anchors manual adjustments. **As shot** returns to the original balance and clears the tint correction.

Changes apply relative channel gains in a camera-derived space before exposure and film response. Positive tint reduces relative green and gives a magenta cast. Negative tint adds green. Both color controls preserve the luminance of a neutral sample. For rendered RGB files or missing calibration, the slider uses a 6,500 K reference and Bradford adaptation coordinates. This cannot reconstruct the original illuminant or recover clipped channels.

### Default detail processing

RAF files start with both switches enabled. Rendered files start with both disabled to avoid doubling corrections already in the file. The model samples 140 small patches of the source and estimates the noise floor from low-variance regions. ISO constrains the estimate. It treats square-root luminance and two color differences separately. A local variance filter targets color speckling and gently smooths noisy luminance. A short-radius sharpening pass acts on luminance, weakens in flat regions and limits overshoot at high-contrast edges. This is a lightweight approximation with its own tuning.

The filters run on linear image data at the requested output size. They account for noise averaging on downsampling. Overlap includes the detail filter footprint as well as the stock and grain kernels. Film grain is generated downstream. To judge camera noise, use Full size, 100% view and both grain layers off. Fast and Fit are reduced-resolution previews.

### Vibrance, saturation and the clean view

Vibrance and Saturation operate on the finished scan before optional Scan grain. Both range from −100% to +100% and bypass processing at zero. Vibrance applies first. It weights muted colors more strongly using the relative spread of the linear sRGB channels. Positive settings reduce the boost for orange hues by up to 45%, including skin, paint and foliage of similar colors. At −100% Vibrance, the strongest colors retain half their chroma.

Saturation scales color differences around the image luminance more evenly. Both controls ease increases near the sRGB boundary. At −100% Saturation the image is monochrome. **Before** and **0% film strength** keep Light, white balance, Vibrance, Saturation and detail adjustments. Both bypass crossover, film development and the daylight model.

## Film strength

Film strength ranges from 0 to 300% in five-point steps. Click a label below the slider to jump to it or double-click the slider to restore 100%. The setting follows each photo through previews and export. It is an artistic control. Photochemical push processing instead involves changing development, often after exposing at a higher effective speed.

- **0% · Clean** bypasses the emulsion and Stock grain while preserving Light, Color, detail corrections and any enabled Scan grain.
- **100% · Stock** is the default film response. The transition from 0 to 100% blends signed square roots of linear RGB, preserving values beyond sRGB for TIFF output. Monochrome films gradually lose color.
- **200% · Creative** applies a separate, stock-specific print curve and saturation treatment to the virtual scan. The original 11 films retain their previous rendering through 300%.
- **300% · Bold** uses a second set of print curves for each film. From 200 to 300% the renderer blends both prints from a single scan in the same signed lightness space. This avoids applying the grain twice. Extra saturation tapers near the color gamut boundary and in the deepest shadows.

CineStill, Phoenix, Switch Azure and High Speed IR vary the reflection before development. Their multipliers at 100, 200 and 300% are 1×, 3× and 4×. In every stock, Stock grain sets the density fluctuation. Contrast affects how visible it is. The print curves interpolate seven monotonic anchors per channel in a square-root representation.

| Film | Creative at 200% | Bold at 300% |
| --- | --- | --- |
| Portra 400 | Teal blacks and peach midtones | Faded blue shadows and warm peach highlights |
| Gold 200 | Warm midtones and a creamy white | Rich amber sun and red-brown shadows |
| Pro 400H | Airy mint shadows and pastel color | High-key print with green midtones and soft highlights |
| Ektar 100 | Warm reds and cool shadows | Stronger blue shadows and intense reds |
| Ektachrome E100 | Cool shadows and pink highlights | Cobalt and berry tones with clear whites |
| Velvia 50 | Violet shadows and bright greens | Deep blues and vivid cyan-green midtones |
| CineStill 800T | Teal shadows and warm highlights | Stronger color separation and red halation |
| LomoChrome Purple | Lavender shadows and pink foliage | Saturated violet, fuchsia and cyan |
| Tri-X 400 | Steeper print curve | Deep blacks, white highlights and hard contrast |
| HP5 Plus | Gentle paper contrast | Open shadows and a softer white point |
| Delta 3200 | Dense midtones and distinct highlights | A darker, more dramatic print with prominent texture |

## Experimental films

The **Experimental** filter brings the eight additions together with LomoChrome Purple. You can compare every film against Before. **Color** includes 15 stocks and **B&W** includes four. Changing filters reuses previews, while changing the photo or its development settings refreshes them. Each stock can use the full 0–300% strength range.

| Film | At 100% | As you move toward 300% |
| --- | --- | --- |
| Aerochrome · RGB | Crimson foliage, blue skies and green shifts in red paint | Raspberry leaves, deeper blue-violet shadows and pink highlights |
| High Speed IR · RGB | Pale leaves against dark skies | Stronger silver contrast and a wider-looking glow around bright edges |
| LomoChrome Turquoise | Turquoise yellows and gold skies | Deeper aqua shadows, warmer clouds and stronger separation |
| Harman Switch Azure | Blue brickwork and peach skies | Deeper violet shadows and rosy highlights |
| Lomo Redscale XR | Amber light and crimson shadows | Fiery orange highlights and wine-red shadows |
| LomoChrome Metropolis | Muted city colors with scarlet accents | Harder olive midtones and warm whites |
| Harman Phoenix 200 | Steep contrast and warm halation | Amber highlights against purple-black shadows |
| Revolog Kolor | Varying patches of colored light | More color exposure, deeper purples and stronger separation |

### Infrared interpretations from a normal camera

In Film mode, Aerochrome and High Speed IR work with visible-light RGB. A regular GFX exposure does not contain an independent near-infrared record. The effect estimates a visual stand-in from the relative red, green and blue intensities. Continuous color weights brighten greens and yellow-greens and subdue blue sky. This can affect green paint or fabric like leaves, miss dry vegetation or react to a strong white balance adjustment. These simulations cannot measure plant health or reliably interpret a converted camera's sensor data.

For Aerochrome, a yellow-filter interpretation routes the proxy infrared, visible red and visible green to the red, green and blue records. The log exposures are gently compressed around 18% gray before applying approximate AR-5 reversal curves read from Kodak AS-77. The three gray points were selected independently at roughly 1.1 density. Some scanner mixing limits fluorescent colors. High Speed IR uses a single silver record and a small visible-red contribution. Its two-scale reflection starts at a lower brightness than the color stocks so bright leaves can bloom.

### Color washes

Revolog Kolor adds three overlapping fields of light to the negative before its density response. A seeded pattern and normalized full-frame coordinates keep the arrangement consistent across zooms, crops and exports. Clicking **New variation** cycles through 12 arrangements per photo. The photo's decoded values determine its seed. A re-encoded version can give a different palette. **Reset all** restores variation 1. The file name includes V01 through V12 for processed Kolor exports.

## Comparing the same capture

The film selector reads profiles from stocks.py. In Film mode the grid beside it shows the clean conversion and all 19 renders from the same decoded photo, with the same Light, Color and detail adjustments. The comparison reuses 320 px previews while settings remain unchanged. The Before tile and the selected film render first. At 0% the stock cards share one rendering. Only Before always omits the scan layer. Selecting a card applies the stock. The 800 px Fast and 1600 px Fit views cache linear source images. Both use the full RAW decode and the same metering as export, so the first load takes longer than switching films. The histogram reports the displayed preview.

Use 100% for a native crop at the selected export size. To isolate texture, toggle Stock grain or Scan grain independently. Before also bypasses density response, spectral mixing, the sharpness model and the simulated scan. Grain settings affect exports. Preview size and Before do not. The small previews estimate the integrated texture at their own resolution.

### Profile data and interpretation

| Stock | Response and scan | Grain and detail |
| --- | --- | --- |
| Kodak Portra 400 | Daylight C-41 negative with a gentle positive scan. The reference rendering is described below. | Estimated 0.010 RMS, 4.6 µm cloud spread. |
| Kodak Ektar 100 | Daylight C-41 density and sensitivity from E-4046. The virtual scanner uses stronger color separation and a 5.5% increase in slope around midgray. | E-4046 MTF fit. Estimated 0.0065 RMS, 3.8 µm cloud spread. |
| Fujichrome Velvia 50 | E-6 slide. Its three density curves decrease with exposure. The output comes from transmitted light, balanced at a selected reference density near log H −0.57. | Published 0.009 RMS, estimated 3.8 µm spread. Detail response fitted to Fujifilm's MTF. |
| CineStill 800T | Approximation. Kodak VISION3 500T ECN-2 curves serve as a proxy for the unpublished 800T C-41 response. A 3200 K spectral fit, partially compensated tungsten cast and red-weighted light spread model the look. | Estimated 0.0115 RMS, 5.2 µm spread. An additional two-radius reflection at 17.6 and 55 µm affects intense lights. |
| Kodak Tri-X 400 | The 120-size D-76 curve near eight minutes from F-4017 supplies a single panchromatic record. One developed silver image feeds all three output channels. The positive scan uses a steeper contrast setting. | Kodak gives 0.017 RMS for HC-110. Using it for D-76 and a 4.9 µm spread are approximations. |
| Kodak Gold 200 | E-7022 daylight C-41 curves at log H −1.14. Warm scanner gains and a gently steeper midrange. | Estimated 0.0105 RMS, 4.8 µm spread and estimated spatial response. Kodak supplies print grain rather than RMS. |
| Fujicolor Pro 400H | AF3-176E daylight C-41 curves. Three effective records, a chosen log H −1.44 reference and a soft, slightly green scan. The proprietary cyan correction layer is not simulated independently. | Published 0.004 RMS at 1.0 above base. Estimated 4.25 µm spread and a fit to the common MTF curve. |
| Kodak Ektachrome E100 | E-4000 E-6 slide with closely matched Status A records. The selected log H −0.92 reference puts a gray patch near 0.9 density. | Published 0.008 RMS at gross density 1.0, estimated 3.65 µm spread and a three-record MTF fit. |
| LomoChrome Purple | Visible-light C-41 interpretation. The color guide informed the layer weights. Green feeds the blue and red records, blue largely feeds green, and red stays red. | Estimated density curves, 0.0105 RMS, 4.65 µm spread and estimated spatial response. |
| Ilford HP5 Plus | Relative density curve for ILFOTEC HC 1+31 at 20 °C for 6½ minutes. A long straight section and a gentler scan preserve midtone separation. | Estimated 0.015 RMS, 4.8 µm spread. |
| Ilford Delta 3200 | EI 3200 in ILFOTEC DD-X 1+4 at 20 °C. The 9½-minute curve interpolates Ilford’s 9- and 12-minute traces. The shoulder compresses highlights. | Estimated 0.028 RMS, 6.4 µm spread. |
| LomoChrome Turquoise | Blue skies turn gold or orange, reds shift toward cobalt, yellows become cyan and greens run toward emerald. Overlapping layer responses also tint neutral midtones. | Estimated RMS 0.011 and 4.8 µm spread. |
| LomoChrome Metropolis | Strong contrast and muted city colors. A smooth, red-sensitive mask retains more color in scarlet details. | Estimated RMS 0.010 and 4.25 µm spread. |
| Lomo Redscale XR | Models exposure through the film base. The red record builds first. Lower exposure deepens crimson shadows and more exposure brings green and blue into highlights. | Estimated RMS 0.012 and 5.2 µm spread. |
| Harman Phoenix 200 | Original Phoenix C-41 curves, a steep positive scan and a warm bias. Bright edges can show red halation from limited antihalation protection. | Estimated 0.021 RMS, 5.6 µm cloud spread and 49 µm outer reflection radius. |
| Harman Switch Azure | Blue light produces the red record, red light produces blue and green remains green. Skies move toward peach and pink, red objects toward blue-violet and yellows toward cyan. | Estimated 0.0195 RMS, 5.3 µm cloud spread and 31 µm outer reflection radius. |
| Aerochrome · RGB | Kodak 1443, AS-77, Figure 1 and page 10. The profile approximates the reversal curves under a No. 12 filter. Synthetic IR and scanner settings are artistic assumptions. | Published 0.023 RMS, estimated 5.3 µm spread. |
| High Speed IR · RGB | Kodak HIE, F-13 page 6. Approximate small-tank D-76 curve for a single silver record. | Published 0.018 RMS, estimated 5.65 µm spread and 60 µm outer glow. |
| Revolog Kolor | The maker describes shifting color gradients on 35 mm film. This interpretation uses Gold curves as a base and models the washes as extra exposures. | Estimated 0.014 RMS, 4.75 µm spread. The default scale uses a 56 mm long edge. |

Lomography's film guides show visual examples and color comparisons. Density, exposure reference, layer response, scan, spatial spread and grain are modeled estimates. For Redscale, compare −1 and +1 EV at 100% strength to see how additional light changes the color balance.

The original Phoenix profile uses approximate readings of HARMAN’s relative log-exposure curves and tungsten wedge traces. The fit treats wedge heights as relative sensitivities, compensates for a 2856 K source and integrates the daylight reflectance basis. Azure’s sheet specifies the switched recording order and shows a wedge spectrogram. Its missing density data are approximated with Phoenix curves, with a separate balance and scan. Records stay in incident-light order until the scanner matrix maps the exchanged couplers, so a simulated base reflection appears on the blue side. The scan, gray placement, sharpness, grain, halo sizes and creative grades are estimates.

For Gold, Pro 400H and E100 the density points are approximate visual readings of the published graphs. The sensitivity fit uses relative log sensitivities interpolated on a 5 nm grid with a flat illuminant and a simplified RGB reflectance basis. Smooth red and blue transitions near 589 and 492 nm leave a complementary green band. This is a three-channel approximation. Scanner gains, partial color separation and artistic print choices are subjective. Fujifilm specifically cautions that its negative granularity and reversal measurements use different conditions.

Both Ilford profiles use a single silver record. Their sensitivity weights approximate the relative shapes of Ilford’s tungsten wedge spectrograms with a daylight RGB basis. Delta has a longer red response. The published curves use relative exposure, so gray placement, the scan, grain and sharpness are modeling choices. Ilford rates Delta 3200 at ISO 1000 in daylight with ID-11 and recommends EI 3200 with extended development. The 200% HP5 print lifts the blacks and lower midtones. The 200% Delta print darkens lower midtones and separates bright lights.

LomoChrome Purple approximates the color changes in Lomography's reference chart. It uses ordinary visible-light files. It does not measure infrared, reconstruct a separate near-infrared channel or model an infrared-converted camera. Actual hue shifts vary with the subject, exposure, film version and scan.

Stock speed is represented by the reference point on each curve. Switching stock keeps a normally metered gray subject near the same positive value. Exposure moves the input along those curves. Lamp spectra, individual crystal distributions and lab printing choices cannot be determined uniquely from a three-channel RAW file. The responses are simulations based on published data and scanner assumptions. No matched negatives were available for calibration.

The earlier five-stock comparison uses the original Portra exposure settings shown in the reference run. Export and preview checks included all five profiles and both file types, plus a native-resolution crop of the original Portra TIFF. A bright rectangle on a dark synthetic frame was also used to check halation, deterministic grain and scan-band boundaries.

## Portra 400 reference model

The reference look is a daylight-balanced Portra 400 negative, developed in C-41 and scanned to a positive. At the default 645 scale the virtual frame measures 56 × 42 mm, a 4∶3 crop of 120 roll film. This matches the GFX 50R aspect ratio and gives a different enlargement factor from 35 mm. The scanner interpretation and grain calibration are adjustable modeling choices. A physical camera, negative and scanner comparison would be needed for a color match to a particular lab.

## From GFX 50R to the emulsion

The GFX 50R records a 43.8 × 32.9 mm Bayer image. At 8256 × 6192, the sensor pitch is about 5.31 µm. Each pixel represents 6.78 µm on the virtual negative. Film dimensions control spatial filtering and the number of developable sites sampled. Sensor dimensions and the RAW decoder control the source detail.

On both public test RAFs, LibRaw exposes an 8280 × 6208 visible array. The recommended crop starts 12 pixels from the left and 8 from the top. The compressed sample has additional row padding. Digital Film uses LibRaw through rawpy for black levels, AHD demosaicing, camera white balance, highlight blending and camera-specific color conversion. It applies the active crop before orientation. The thumbnail supplies camera metadata only.

The decoder delivers a linear 16-bit Rec.2020 buffer with automatic brightness disabled. Working bands use float32. Blend scales white balance relative to its largest gain, so the renderer restores the gain relative to green in floating point. This keeps values above unity available for the film shoulder. Clipped photosites cannot supply missing scene detail.

Auto exposure puts the 99th percentile of scene luminance near 0.83, limited to −0.55 through +1.45 stops. A bright sign covering a small area therefore has less influence than a broad highlight. For an intentionally dark night exposure, turn off Auto to judge the manual exposure from the sensor baseline. Shadows and Highlights apply a continuous luminance-dependent exposure offset below or above 18% gray. The same scalar reaches all channels. Before uses the adjusted linear image through a plain sRGB display transform.

## Color and density

Kodak publication E-4050, January 2025, page 4 contains the three daylight Status M curves. The 22 sets of coordinates in stocks.py were read from the plotted lines. Their stored precision allows interpolation and does not imply that Kodak measured density to three decimal places.

1. The layer sensitivity matrix maps linear Rec.2020 to relative exposure in each emulsion record. Its fit uses approximate log sensitivities from the published curves, exponentiated and integrated against a smooth RGB reflectance basis and mean D50/D65 daylight. The basis was evaluated with Lumière's CIE utilities on the 380–780 nm grid at 10 nm spacing. Row normalization preserves neutral exposure.
2. Map 18% gray to the published reference of log H = −1.44. For each record, log H = −1.44 + log10(record / 0.18). Use monotone cubic interpolation within the measured interval and clamp outside the plotted range. This models the soft toe and the different red, green and blue slopes. The assumed position of metered gray is a calibration choice.
3. Apply a two-scale approximation to the published modulation transfer function. A narrow Gaussian models detail loss. A wider subtractive component models edge enhancement during development. The widths are 5.745 and 25.083 µm. The per-record mixture gives lower fine-detail contrast in the red record. No general-purpose sharpening follows the scan.
4. Introduce spatial density fluctuations from the probabilistic model below.
5. A negative transmits a fraction 10^−D. The log ratio of the midgray transmission to the observed transmission equals D − Dgray. This removes the mask in the density domain. Divide by estimated local slopes 0.533, 0.555 and 0.635. A separate monotone scanner curve maps gray near 0.184 linear, retains a small black floor and compresses the positive's highlights. Kodak's graph ends while the film is still rising. The output shoulder belongs to this scan.
6. A partial inverse of the spectral mixing matrix restores color separation. The 68% correction leaves some interaction among the layers. The TIFF branch converts extended linear RGB into ROMM RGB before clipping. The JPEG branch maps to sRGB.

Three sensor channels cannot uniquely reconstruct the spectrum of a neon tube, skin or a dye. Portra starts with as-shot white balance and a daylight fit. Mixed lighting, saturated LEDs, high-ISO noise and infrared capture can depart substantially from that fit. For the converted X-E1, use the dedicated 590 nm IR mode described above.

## Original stock grain at different sizes

Film exposes silver-halide crystals. C-41 development produces dye clouds and subsequent processing removes the silver. This model represents the resulting density statistically. It groups developable sites within each sample so the cost stays manageable on a desktop CPU.

The effective maximum density above base is 2.85. Coverage probability p is the interpolated density above base divided by this capacity. An area containing N sites has a binomial count with variance Np(1−p). The variance of the corresponding density is capacity² × p(1−p) / N. This makes the noise depend on both local exposure and projected pixel area.

Kodak lists Print Grain Index values 25, 37 and 59 for 120 film at three enlargement factors. Those are perceptual values for a 6 × 6 cm negative. The estimated RMS density of 0.010 at unit density through a 48 µm reference aperture is an independent working assumption. The count at native resolution is about 470 effective sites per record per sample. This parameter represents aggregate behavior.

For smaller site counts the renderer uses a tabulated binomial quantile function. Above 1,100 effective sites it uses the large-population normal approximation. A shared component and three independent components have weights 0.96 and 0.28 to approximate the luminance-dominant grain of a color scan. Dye-cloud spread uses an estimated 4.6 µm Gaussian. A box-aperture variance correction keeps subpixel clouds from making a smaller export look grainier than a larger one. Grain strength scales the density fluctuations.

The seed comes from a sample of the decoded pixels. Spatially indexed random fields and overlapping bands keep repeated exports and detail crops registered at a given output size. Fit renders on a shorter grid of at most 1600 pixels and integrates grain over the larger area represented by each preview pixel. Inspect the file at 100% to judge structure. Changing resolution resamples the linear source and recalculates the virtual scan.

## Capture One handoff

The uncompressed RGB TIFF uses three unsigned 16-bit samples per pixel. Its embedded ICC v2 matrix profile specifies D50 ROMM RGB, the ProPhoto RGB primaries, a 1.8 transfer exponent and a linear toe. The JPEG uses 8-bit sRGB, full chroma resolution and an embedded sRGB profile. The browser preview shows the sRGB rendition. Colors preserved in the wide-gamut TIFF can exceed the preview's gamut. The film rendering is baked into both files.

## Reference run

The two public source files are CC0 submissions from the raw.pixls.us collection. The images show San Francisco's Ferry Building, taken seconds apart in daylight. Both RAF variants decoded to 8256 × 6192. Both are ISO 100. The compressed RAF was used for the earlier reference exports.

| File | Variant | SHA-256 |
| --- | --- | --- |
| [2979](https://raw.pixls.us/getfile.php/2979/nice/Fujifilm%20-%20GFX%2050R%20-%2014bit%2014bit%20compressed%20%283%3A2%29.raf) | Lossless compressed | 35109fc20a849026c43c47674902431ef5a2d54b09b616995263dc75df17912f |
| [2980](https://raw.pixls.us/getfile.php/2980/nice/Fujifilm%20-%20GFX%2050R%20-%2014bit%2014bit%20uncompressed%20%283%3A2%29.raf) | Uncompressed | 9d0570010a36fda60823de10837c47b39d7693ad8a87e531c859cfe411e41172 |

To reproduce the original sample, choose Original grain with 645 scale and Interlayer effect off, turn off Sharpening and Noise reduction, restore As shot, leave Saturation at 0%, and use Auto (+0.97 EV on 2979), Exposure +0.2, Shadows +0.50, Highlights −0.15, Stock grain 100%, Scan grain off, Full size, JPEG quality 96 or 16-bit TIFF. The test compared the decoded TIFF against the render array and checked four detail crops for exact pixel agreement. It also checked the JPEG's dimensions and embedded profile. These tests ran on Linux with the pinned packages. They exercise file generation and the local browser interface. Windows startup and Capture One import still need a Windows run.

## RAW editor checks

On frame 2979 the initial white balance read approximately 4,700 K. With both switches disabled and color settings reset, all five 640 px TIFF render arrays matched the previous build. With both enabled, a full-size Portra render at 5,200 K, Tint +7 and Saturation +10% was saved as a 16-bit TIFF and read back. Four independently rendered 512 × 384 regions agreed exactly with the corresponding pixels in that file. The browser test also exercised the comparison grid, WB reset and both export formats. Higher ISO checks used synthetic noise. Real high-ISO RAFs may warrant further tuning.

## Eleven-stock checks

On the same public GFX 50R frame, the five original profiles matched the preceding RAW editor's 16-bit test crops at strengths of 0, 65, 100, 165 and 200%. All 11 profiles were exercised at 300% through JPEG and 16-bit TIFF, and at intermediate strengths. At native size, independently rendered overlapping regions agreed within one 16-bit code value. A full 8256 × 6192 Gold 200 TIFF at 300% matched the render array and four native crops exactly. The browser test also selected a stock from the 12-tile grid and checked 300% Gold TIFF and 255% Purple JPEG exports. Testing used Linux and Chromium with the pinned packages. Windows launch and third-party editor import remain unverified.

## Experimental build checks

The 11 earlier profiles matched the previous build's 512 px GFX 50R reference renders at 100, 200 and 300%. The nine experimental profiles passed overlapping native crop tests and both JPEG and 16-bit TIFF export checks. All 12 Kolor variations produced distinct results with grain disabled, and returning to the first reproduced its exact pixels. A 51 MP Kolor TIFF with variation 11 at 225% matched four native 512 × 384 crops pixel for pixel. The local Chromium test opened all four filters, exported Aerochrome TIFF and Kolor JPEG and switched between stocks without losing the variation. The Windows launcher and external editor import still need a Windows test.

## Reading and data sources

- [LomoChrome Turquoise film guide](https://cdn.downloads.lomography.com/downloads/turquoise-film-guide.pdf) — p. 2, false-color chart and sky.
- [LomoChrome Metropolis film guide](https://cdn.downloads.lomography.com/downloads/lomochrome-metropolis-film-guide.pdf) — pp. 2–3, muted colors and selective reds.
- [Redscale XR film guide](https://cdn.downloads.lomography.com/downloads/redscale-film-guide.pdf) — pp. 2–3, ISO 50–200 exposure examples.
- [HARMAN Phoenix 200, September 2024](https://www.harmanphoto.co.uk/amfile/file/download/file/1963/product/2157/) and [original November 2023 sheet](https://www.bhphotovideo.com/lit_files/1066280.pdf), pp. 1–3.
- [HARMAN Switch Azure, B26](https://www.harmanphoto.co.uk/amfile/file/download/file/1969/product/2229/), pp. 1–2.
- [Kodak Aerochrome III Infrared Film 1443, AS-77](https://125px.com/docs/unsorted/kodak/EN_ti2562.pdf) — color routing, granularity and characteristic curves.
- [Kodak High Speed Infrared, F-13](https://125px.com/docs/film/kodak/f13-HIE.pdf) — spectral response, granularity and HIE curve.
- [USGS, Understanding Color-Infrared Photographs](https://pubs.usgs.gov/fs/2001/0129/report.pdf) — mapping and interpretation.
- [Revolog Kolor](https://www.revolog.net/products/kolor) — maker's description of the color gradients.

The comparison images use the GFX 50R reference frame and two CC0 photographs from Wikimedia Commons, [Red Barn in Spring by Tungilik](https://commons.wikimedia.org/wiki/File:Red_Barn_in_Spring.JPG) and [Lush green park with wooden bridge over a stream by Brian I. Smith](https://commons.wikimedia.org/wiki/File:Lush_green_park_with_wooden_bridge_over_a_stream.jpg).


- [Kodak Gold 200, E-7022](https://business.kodakmoments.com/sites/default/files/files/resources/E7022_Gold_200.pdf) — pp. 3–4, print grain, sensitivity and density.
- [Fujifilm Pro 400H, AF3-176E](https://asset.fujifilm.com/www/in/files/2020-07/eda98c2cfd28460d1da2dc2c498a636d/films_pro-400h_datasheet_01.pdf) — §§14–21, emulsion, granularity, density, sensitivity and MTF.
- [Kodak Ektachrome E100, E-4000](https://www.kodakprofessional.com/sites/default/files/wysiwyg/pro/resources/e4000_ektachrome_100.pdf) — pp. 3–4, E-6 response, granularity, MTF and spectral curves.
- [Ilford HP5 Plus technical information, November 2018](https://www.ilfordphoto.com/amfile/file/download/file/1903/product/691/) — pages 1 and 5.
- [Ilford Delta 3200 technical information, June 2025](https://www.ilfordphoto.com/amfile/file/download/file/1913/product/683/) — pages 1, 3 and 5.
- [Lomography, LomoChrome Purple film guide](https://cdn.downloads.lomography.com/downloads/lomochrome-purple-film-guide.pdf) and [color comparison](https://www.lomography.com/magazine/353954-guide-to-lomography-color-shifting-film-stocks-lomochrome-purple) — published example colors and C-41 process.

- [Colour, Kang et al. (2002) implementation](https://colour.readthedocs.io/en/master/_modules/colour/temperature/kang2002.html) — temperature to chromaticity approximation.
- [LibRaw, XYZ to camera matrix](https://www.libraw.org/node/2099) — camera calibration matrix convention.

- [Kodak Ektar 100, E-4046](https://kodakprofessional.com/sites/default/files/2025-07/e4046.pdf) — characteristic, spectral and MTF curves, plus print grain.
- [Fujifilm Velvia 50, AF3-0221E2](https://asset.fujifilm.com/www/in/files/2020-07/fcc8016d9ffc8503faacbc39c9b827c4/films_velvia-50_datasheet_01.pdf) — sections 17–21, granularity and reversal response.
- [Kodak Tri-X, F-4017](https://www.kodakprofessional.com/sites/default/files/wysiwyg/film/f4017_trix_320400.pdf) — pp. 7–9, 400TX granularity, spectral sensitivity, MTF and D-76 curves.
- [CineStill 800T 120](https://cinestillfilm.com/collections/800t-filmfamily/products/800tungsten-high-speed-color-film-120-format-retail) and [Kodak VISION3 500T, H-1-5219](https://www.kodak.com/content/products-brochures/motion-picture/KODAK-VISION3-5219-7219-technical-information.pdf) — tungsten stock description and the sensitometric proxy.

- [Fujifilm GFX 50R specifications](https://fujifilm-dsc.com/en-int/manual/gfx50r/technical_notes/spec/index.html) — sensor geometry and supported RAF formats.
- [LibRaw API notes](https://www.libraw.org/node/34) and [rawpy postprocessing parameters](https://letmaik.github.io/rawpy/api/rawpy.Params.html) — sensor processing and level handling.
- [Kodak Professional Portra 400, E-4050](https://www.kodakprofessional.com/sites/default/files/2025-07/e4050.pdf) — daylight balance, print grain, spectral sensitivities, density curves and modulation transfer.
- [Lumière, spectral generator](https://github.com/DatanoiseTV/lumiere/tree/5819ecd/tools/spectra) — reflectance basis and CIE integration used in the spectral fit.
- [Newson, Faraj, Galerne and Delon, Realistic Film Grain Rendering](https://www.ipol.im/pub/art/2017/192/) — stochastic grain and scale dependence. This implementation uses aggregate counts in place of Monte Carlo sampling of individual grain disks.
- [ICC ROMM RGB specification](https://registry.color.org/rgb-registry/files/ROMMRGB.pdf) — primaries, white point and encoding.
- [Capture One's external editor guidance](https://support.captureone.com/hc/en-us/articles/360002638238-Making-image-adjustments-with-an-external-editor) — 16-bit ProPhoto RGB workflow.
- [RAW sample collection](https://raw.pixls.us/) — original RAFs and licensing.
