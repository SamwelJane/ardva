// Mozilla's PDF reader, built as a file of its own (/assets/pdf.js): it is fetched only when a PDF is opened. The legacy
// build carries what browsers older than this year's do not have yet; the plain one shows nothing on them.
export { GlobalWorkerOptions, getDocument } from "pdfjs-dist/legacy/build/pdf.mjs";
