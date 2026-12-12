# Product and creative images
Use for product listing images, lifestyle scenes, campaign visuals and reference frames. Read execution.md first.

Identify the deliverable, dimensions/format if specified, background, product identity and text that must be exact. Use the user's selected photos as identity references. Keep distinguishing proportions, labels and materials; ask when a visible product detail cannot be inferred. Never invent specifications or endorsements.

Separate subject, composition, environment, light, style and required exclusions. Add only details that improve the brief, not generic quality adjectives. Query the selected model schema and accepted reference fields; do not copy model limits from a prompt guide. Use only one source per request, imageAssetIds or imageUrls. The service owns material validation.

For one image, estimate and submit one confirmed task. For variants, describe how they differ (background, composition or audience) and create one explicit workflow step per requested task with workflows.md. Do not submit extra candidates to improve your confidence without approval. For reference images used downstream, download then upload through the confirmed workflow and wait for processing before the video task.

Deliver completed images with file paths, a short description of each version, and any obvious uncertainty. If the agent can view images, inspect identity, requested text and composition; do not claim visual review otherwise. Revisions create separately approved tasks and preserve previous results.

Example: “Make a clean product listing photo from this bottle.” Preserve the bottle and label, clarify an essential output requirement only if missing, and use a supported image request. Asking for a prompt alone must not create an image.

MiniMax H3 Image and Highspeed support up to 16 owned references and n=1–10 images per task. Default to n=1; use either a multi-image task or separate variant steps without multiplying both. Obtain the model's estimate, and download each completed image by its output index. Use model-specific asset checks; Ark review is not required for MiniMax.

## Kling Image 4.0

Use `kling-image-4.0` with `resultType: "single"` and `n` from 1 to 9 for independent images, or `resultType: "series"` and a string `seriesAmount` from `"2"` to `"10"` or `"auto"` for related images. Choose 2k, 4k or 8k. Reference entries use `{type: "refer_image", assetId, id}`. Give each reference a distinct ID and refer to it in the prompt as `@id`. Estimate the selected mode and resolution, then download the returned images in output-index order.

## Seedream 5.5 (CLI 0.7.4)

Choose `dola-seedream-5-5-261028` for 1K/1.5K/2K, PNG by default or JPEG, one image per request. Custom output spans 921,600–4,624,220 pixels, ratio 1:16–16:1, no multiple-of-16 requirement. Use at most 10 reference images via IDs OR URLs; never mix them. Check capabilities and the service quote before executing. Other Seedream models keep their own defaults and limits.

For Nano Banana 3 in CLI 0.10.3 or later, inspect
`gemini-nano-banana-3` and choose the mode before estimating. Use
`reference` for generation and edits with 0–14 sources (1K by default, optional 2K, or 4K from CLI 0.10.4), `cutout` for transparent
backgrounds, `upscale` for one source at a time, and `layers_png` for PNG layers.
See [request examples](../api.md#nano-banana-3). Use the returned file order and MIME
types when downloading layers.
