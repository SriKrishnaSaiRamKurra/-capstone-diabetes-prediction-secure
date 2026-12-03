// services/api.js
// Centralised Axios instance for all backend API calls.

import axios from 'axios'

const BASE_URL = import.meta.env.VITE_API_URL || ''
const TOKEN_KEY = 'diabetesxai_token'
const USER_KEY = 'diabetesxai_user'

const api = axios.create({
  baseURL: BASE_URL,
  headers: { 'Content-Type': 'application/json' },
  timeout: 30_000,   // 30s — SHAP computation can be slow on first call
})

export function getAuthToken() {
  return localStorage.getItem(TOKEN_KEY)
}

export function getStoredUser() {
  try {
    const raw = localStorage.getItem(USER_KEY)
    return raw ? JSON.parse(raw) : null
  } catch {
    return null
  }
}

export function saveAuthSession(token, user) {
  localStorage.setItem(TOKEN_KEY, token)
  localStorage.setItem(USER_KEY, JSON.stringify(user))
  window.dispatchEvent(new Event('auth-changed'))
}

export function clearAuthSession() {
  localStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem(USER_KEY)
  window.dispatchEvent(new Event('auth-changed'))
}

// ── Request Interceptor ───────────────────────────────────────────────────────
api.interceptors.request.use((config) => {
  const token = getAuthToken()
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

// ── Response Interceptor ──────────────────────────────────────────────────────
// Unwrap data and normalise errors so callers always get { data } or throw Error.
api.interceptors.response.use(
  (response) => response.data,
  (error) => {
    if (error.response?.status === 401) {
      const path = window.location.pathname
      clearAuthSession()
      if (path !== '/login' && path !== '/register') {
        window.location.href = '/login'
      }
    }
    const details = error.response?.data?.details
    const message =
      (Array.isArray(details) && details.length > 0 ? details.join(' ') : null) ||
      error.response?.data?.error ||
      error.response?.data?.message ||
      error.message ||
      'Network error. Please try again.'
    return Promise.reject(new Error(message))
  }
)

// ── Auth API Methods ──────────────────────────────────────────────────────────

export const registerUser = async (payload) => {
  const data = await api.post('/api/auth/register', payload)
  saveAuthSession(data.access_token, data.user)
  return data
}

export const loginUser = async (payload) => {
  const data = await api.post('/api/auth/login', payload)
  saveAuthSession(data.access_token, data.user)
  return data
}

export const logoutUser = () => {
  clearAuthSession()
}

export const getCurrentUser = () => api.get('/api/auth/me')

// ── API Methods ───────────────────────────────────────────────────────────────

/** Submit health parameters and get a diabetes risk prediction. */
export const predictDiabetes = (formData) =>
  api.post('/api/predict', formData)

/** Fetch paginated prediction history. */
export const getPredictionHistory = (page = 1, limit = 10) =>
  api.get(`/api/history?page=${page}&limit=${limit}`)

/** Fetch a single history record by ID. */
export const getHistoryRecord = (id) =>
  api.get(`/api/history/${id}`)

/** Delete a single history record. */
export const deleteHistoryRecord = (id) =>
  api.delete(`/api/history/${id}`)

/** Fetch evaluation metrics for all trained models. */
export const getModelMetrics = () =>
  api.get('/api/models')

/** Check backend health. */
export const checkHealth = () =>
  api.get('/api/health')
