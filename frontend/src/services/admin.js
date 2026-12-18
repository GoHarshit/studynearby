import api from "../api";

export const getAdminTickets = (params = {}) =>
  api
    .get("/admin/support/tickets", { params })
    .then((response) => response.data);

export const getAdminTicket = (id) =>
  api.get(`/admin/support/tickets/${id}`).then((response) => response.data);

export const updateAdminTicket = (id, payload) =>
  api
    .patch(`/admin/support/tickets/${id}`, payload)
    .then((response) => response.data);

export const getAdminUsers = (params = {}) =>
  api.get("/admin/users", { params }).then((response) => response.data);

export const updateAdminUser = (id, payload) =>
  api.patch(`/admin/users/${id}`, payload).then((response) => response.data);

export const updateAdminUserStatus = (id, is_active) =>
  api
    .patch(`/admin/users/${id}/status`, { is_active })
    .then((response) => response.data);

export const anonymizeAdminUser = (id) =>
  api.delete(`/admin/users/${id}`).then((response) => response.data);

export const getAdminAds = (params = {}) =>
  api.get("/admin/ads", { params }).then((response) => response.data);
