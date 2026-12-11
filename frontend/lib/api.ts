import axios, { AxiosInstance, AxiosRequestConfig } from 'axios';
import { auth } from './firebase';

const BASE_URL = process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000';

/** Create an axios instance that auto-attaches Firebase JWT */
function createApiClient(): AxiosInstance {
  const client = axios.create({
    baseURL: `${BASE_URL}/api/v1`,
    timeout: 300_000,
  });

  // Request interceptor â€” attach current user's ID token
  client.interceptors.request.use(async (config) => {
    const user = auth?.currentUser;
    if (user) {
      const token = await user.getIdToken();
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  });

  // Response interceptor â€” normalise errors
  client.interceptors.response.use(
    (res) => res,
    (error) => {
      const detail = error.response?.data?.detail;
      const msg = typeof detail === 'string' ? detail
        : Array.isArray(detail) ? detail.map((item: { msg?: string }) => item.msg ?? 'Invalid input').join('. ')
        : error.message ?? 'An unexpected error occurred.';
      return Promise.reject(new Error(msg));
    }
  );

  return client;
}

export const api = createApiClient();

// â”€â”€ Typed API helpers â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

export interface UploadResponse {
  job_id: string;
  status: string;
  credits_remaining: number;
  estimated_duration: number;
}

export interface ClipResult {
  index: number;
  title: string;
  hook_score: number;
  duration: number;
  download_url: string | null;
  captions_preview: string;
}

export interface JobStatus {
  job_id: string;
  status: 'queued' | 'processing' | 'completed' | 'failed' | 'expired';
  progress: number;
  step: string | null;
  output_url: string | null;
  output_url_expires_at?: string | null;
  thumbnail_url: string | null;
  expires_at: string | null;
  duration: number | null;
  filename: string;
  caption_language: string;
  created_at: string;
  error_message: string | null;
  stage_index?: number;
  retry_count?: number;
  retry_at?: string | null;
  clips?: ClipResult[];
  current_clip?: number;
  clip_count?: number;
  refund_pending?: boolean;
}

export interface CreditBalance {
  credits: number;
  is_paid: boolean;
  plan: string;
  unlimited: boolean;
  role: string;
}

export async function uploadVideo(
  file: File,
  captionLanguage: 'hinglish' | 'hindi' | 'english',
  deviceId: string,
  onProgress?: (percent: number) => void
): Promise<UploadResponse> {
  const formData = new FormData();
  formData.append('file', file);
  formData.append('caption_language', captionLanguage);
  formData.append('device_id', deviceId);

  const res = await api.post<UploadResponse>('/upload', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    onUploadProgress: (e) => {
      if (onProgress && e.total) {
        onProgress(Math.round((e.loaded * 100) / e.total));
      }
    },
  } as AxiosRequestConfig);

  return res.data;
}

export async function getJobStatus(jobId: string): Promise<JobStatus> {
  const res = await api.get<JobStatus>(`/jobs/${encodeURIComponent(jobId)}`, { params: { _fresh: Date.now() } });
  return res.data;
}

export async function downloadJob(jobId: string, clipIndex = 1): Promise<void> {
  const response = await api.get<Blob>(`/jobs/${encodeURIComponent(jobId)}/download`, { responseType: 'blob', params: { clip_index: clipIndex } });
  const objectUrl = URL.createObjectURL(response.data);
  const link = document.createElement('a');
  link.href = objectUrl;
  link.download = `klipshort-${jobId}-short-${clipIndex}.mp4`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  // Allow the browser to start saving the blob before releasing it.
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 60_000);
}

export async function retryJob(jobId: string): Promise<void> {
  await api.post(`/jobs/${encodeURIComponent(jobId)}/retry`);
}

export async function getCredits(): Promise<CreditBalance> {
  const res = await api.get<CreditBalance>('/users/me/credits');
  return res.data;
}

export interface PromoCode {
  code: string;
  credits: number;
  unlimited: boolean;
  active: boolean;
  redemption_count: number;
  created_at: string | null;
  revoked_at: string | null;
  created_by: string | null;
}

export interface AdminUser extends CreditBalance {
  uid: string;
  email: string | null;
  display_name: string | null;
  created_at: string | null;
}

export async function redeemCode(code: string): Promise<CreditBalance> {
  return (await api.post<CreditBalance>('/credits/redeem', { code })).data;
}

export async function listPromoCodes(): Promise<PromoCode[]> {
  return (await api.get<PromoCode[]>('/admin/codes')).data;
}

export async function createPromoCode(payload: { code: string; credits: number; unlimited: boolean; active: true }): Promise<PromoCode> {
  return (await api.post<PromoCode>('/admin/codes', payload)).data;
}

export async function revokePromoCode(code: string): Promise<PromoCode> {
  return (await api.patch<PromoCode>(`/admin/codes/${encodeURIComponent(code)}/revoke`)).data;
}

export async function listAdminUsers(): Promise<AdminUser[]> {
  return (await api.get<AdminUser[]>('/admin/users')).data;
}

export async function updateUserAccess(uid: string, payload: { credits?: number; unlimited?: boolean }): Promise<AdminUser> {
  return (await api.patch<AdminUser>(`/admin/users/${encodeURIComponent(uid)}/access`, payload)).data;
}
