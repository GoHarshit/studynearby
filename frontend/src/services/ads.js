import api from "../api";
export const browseAds = (params = {}) =>
  api.get("/ads", { params }).then((r) => r.data);
export const getAd = (id) => api.get(`/ads/${id}`).then((r) => r.data);
export const getMyAds = () => api.get("/ads/my").then((r) => r.data);
export const createAd = (payload) =>
  api.post("/ads", payload).then((r) => r.data);
export const updateAd = (id, payload) =>
  api.put(`/ads/${id}`, payload).then((r) => r.data);
export const updateAdStatus = (id, status) =>
  api.patch(`/ads/${id}/status`, { status }).then((r) => r.data);
export const uploadAttachment = (id, file) => {
  const body = new FormData();
  body.append("file", file);
  return api.post(`/ads/${id}/attachments`, body).then((r) => r.data);
};
