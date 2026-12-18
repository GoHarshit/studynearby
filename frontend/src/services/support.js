import api from "../api";

export const getSupportTickets = () =>
  api.get("/support/tickets").then((response) => response.data);

export const createSupportTicket = (payload) =>
  api.post("/support/tickets", payload).then((response) => response.data);

export const getSupportTicket = (id) =>
  api.get(`/support/tickets/${id}`).then((response) => response.data);

export const createSupportMessage = (id, body) =>
  api
    .post(`/support/tickets/${id}/messages`, { body })
    .then((response) => response.data);
