import api from "../api";
const toPaise = (rupees) => Math.round(Number(rupees) * 100);
export const createOffer = (conversationId, payload) =>
  api
    .post(`/marketplace/conversations/${conversationId}/deals`, {
      amount_paise: toPaise(payload.amount_rupees),
      scope: payload.scope,
      deadline: payload.deadline || null,
    })
    .then((r) => r.data);
export const counterOffer = (dealId, payload) =>
  api
    .post(`/marketplace/deals/${dealId}/counter`, {
      amount_paise: toPaise(payload.amount_rupees),
      scope: payload.scope,
      deadline: payload.deadline || null,
    })
    .then((r) => r.data);
export const getDeals = () => api.get("/marketplace/deals").then((r) => r.data);
export const acceptDeal = (id) =>
  api.post(`/marketplace/deals/${id}/accept`).then((r) => r.data);
export const rejectDeal = (id) =>
  api.post(`/marketplace/deals/${id}/reject`).then((r) => r.data);
export const getOrders = () =>
  api.get("/marketplace/orders").then((r) => r.data);
export const rateHelper = (orderId, payload) =>
  api
    .post(`/marketplace/orders/${orderId}/rating`, payload)
    .then((r) => r.data);
export const markDelivered = (id, formData) =>
  api.post(`/marketplace/orders/${id}/deliver`, formData).then((r) => r.data);
export const startOrderWork = (id) =>
  api.post(`/marketplace/orders/${id}/start`).then((r) => r.data);
export const addOrderProgress = (id, note) =>
  api.post(`/marketplace/orders/${id}/progress`, { note }).then((r) => r.data);
export const confirmCompletion = (id) =>
  api.post(`/marketplace/orders/${id}/confirm`).then((r) => r.data);

export async function checkoutOrder(id) {
  const { data: config } = await api.get("/payments/config");
  if (!config.available) {
    throw new Error(config.message || "Payments are not available right now.");
  }
  const { data: checkout } = await api.post(`/payments/checkout/${id}`);

  if (config.provider === "mock") {
    return api.post(`/payments/mock/complete/${id}`).then((r) => r.data);
  }

  if (!window.Razorpay) {
    await new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = "https://checkout.razorpay.com/v1/checkout.js";
      script.onload = resolve;
      script.onerror = reject;
      document.body.appendChild(script);
    });
  }

  return new Promise((resolve, reject) => {
    const checkoutWindow = new window.Razorpay({
      key: checkout.key_id || config.razorpay_key_id,
      amount: checkout.amount,
      currency: "INR",
      name: "StudyNearby",
      description: "Assignment payment",
      order_id: checkout.order_id,
      handler: async (response) => {
        try {
          const result = await api.post("/payments/verify-checkout", {
            razorpay_order_id: response.razorpay_order_id,
            razorpay_payment_id: response.razorpay_payment_id,
            razorpay_signature: response.razorpay_signature,
          });
          resolve(result.data);
        } catch (error) {
          reject(error);
        }
      },
      modal: {
        ondismiss: () =>
          reject(new Error("Payment window closed before completion.")),
      },
    });
    checkoutWindow.open();
  });
}
