import React from "react";
import { createRoot } from "react-dom/client";
import App from "./App.jsx";
import UploadPage from "./components/UploadPage.jsx";
import "./index.css";

const isUpload = window.location.pathname.startsWith("/upload");

createRoot(document.getElementById("root")).render(
  <React.StrictMode>{isUpload ? <UploadPage /> : <App />}</React.StrictMode>,
);
