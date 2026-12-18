import axios from "axios";

const api = axios.create({
  baseURL: (import.meta.env.VITE_API_URL || "http://127.0.0.1:8000").replace(
    /\/$/,
    "",
  ),
  timeout: 20000,
});

api.interceptors.request.use((config) => {
  const token = localStorage.getItem("studynearby_token");
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      localStorage.removeItem("studynearby_token");
      localStorage.removeItem("studynearby_user");
    }
    return Promise.reject(error);
  },
);

export function errorMessage(error) {
  const detail = error?.response?.data?.detail;
  if (Array.isArray(detail)) return detail.map((x) => x.msg).join(", ");
  return detail || error?.message || "Something went wrong. Please try again.";
}
export default api;
