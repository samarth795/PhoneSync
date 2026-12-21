import "./focus";
import React from "react";
import { createRoot } from "react-dom/client";
import App from "./App.jsx";
const UploadPage = React.lazy(() => import("./components/UploadPage.jsx"));
import "./index.css";

const isUpload = window.location.pathname.startsWith("/upload");

createRoot(document.getElementById("root")).render(
  <React.Suspense fallback={<p role="status">Opening PhoneSync…</p>}>
    {isUpload ? <UploadPage /> : <App />}
  </React.Suspense>,
);
