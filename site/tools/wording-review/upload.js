window.setupPaidToolUpload({
  productCategory: "prose-review",
  submitPath: "/prose-review/submit",
  fields: [
    { type: "file",  name: "file",  elementId: "file-input", required: true, maxBytes: 20 * 1024 * 1024 },
    { type: "text",  name: "mode",  elementId: "mode-input", required: false },
    { type: "email", name: "email", elementId: "email-input", required: false },
  ],
});
