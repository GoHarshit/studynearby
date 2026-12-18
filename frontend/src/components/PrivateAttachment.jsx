import { useEffect, useState } from "react";
import api, { errorMessage } from "../api";

function formatSize(bytes) {
  if (!Number.isFinite(bytes) || bytes <= 0) return "";
  return bytes < 1024 * 1024
    ? `${Math.ceil(bytes / 1024)} KB`
    : `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export default function PrivateAttachment({
  url,
  filename,
  contentType,
  size,
}) {
  const [objectUrl, setObjectUrl] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    let createdUrl = "";
    setLoading(true);
    setError("");

    api
      .get(url, { responseType: "blob" })
      .then(({ data }) => {
        createdUrl = URL.createObjectURL(data);
        if (active) setObjectUrl(createdUrl);
        else URL.revokeObjectURL(createdUrl);
      })
      .catch((requestError) => {
        if (active) setError(errorMessage(requestError));
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
      if (createdUrl) URL.revokeObjectURL(createdUrl);
    };
  }, [url]);

  if (loading) return <p className="muted">Loading {filename}…</p>;
  if (error) return <p className="error">{error}</p>;
  if (!objectUrl) return null;

  return (
    <div className="private-attachment">
      {contentType.startsWith("image/") && (
        <a
          href={objectUrl}
          target="_blank"
          rel="noreferrer"
          className="attachment-image-link"
        >
          <img src={objectUrl} alt={filename} className="attachment-image" />
        </a>
      )}
      <a href={objectUrl} download={filename}>
        {filename}
      </a>
      {size > 0 && <small className="muted">{formatSize(size)}</small>}
    </div>
  );
}
