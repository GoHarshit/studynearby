import api from "../api";
export const createConversation = (ad_id) =>
  api.post("/conversations", null, { params: { ad_id } }).then((r) => r.data);
export const getConversations = () =>
  api.get("/conversations").then((r) => r.data);
export const getConversation = (id) =>
  api.get(`/conversations/${id}`).then((r) => r.data);
export const closeConversation = (id) =>
  api.patch(`/conversations/${id}/close`).then((r) => r.data);
export const getMessages = (id, page = 1) =>
  api
    .get(`/conversations/${id}/messages`, { params: { page } })
    .then((r) => r.data);
export const markRead = (id) =>
  api.patch(`/conversations/${id}/read`).then((r) => r.data);
export const uploadChatAttachment = (conversationId, file) => {
  const body = new FormData();
  body.append("file", file);
  return api
    .post(`/conversations/${conversationId}/attachments`, body)
    .then((r) => r.data);
};

export function chatSocketUrl(conversationId) {
  const base = (
    import.meta.env.VITE_API_URL || "http://127.0.0.1:8000"
  ).replace(/\/$/, "");
  const wsBase = base.replace(/^https:/, "wss:").replace(/^http:/, "ws:");
  const token = localStorage.getItem("studynearby_token");
  return `${wsBase}/ws/chat/${conversationId}?token=${encodeURIComponent(token || "")}`;
}
