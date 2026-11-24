export const API_BASE = import.meta.env.VITE_API_BASE_URL || '/api/v1';

export interface Metric {
  label: string;
  value: number | null;
  unit: string;
  status: string;
}

export interface LayerInfo {
  id: string;
  label: string;
  group: string;
  color: string;
  available: boolean;
  feature_count: number | null;
  kind?: 'raster';
}

export interface DatasetFile {
  name: string;
  path: string;
  format: string;
  size_bytes: number;
  category: string;
}

export interface Overview {
  district: string;
  metrics: Metric[];
  layers: LayerInfo[];
  dataset_groups: Array<{ name: string; files: number }>;
  data_files: DatasetFile[];
  data_root: string;
}

export interface RasterPreview {
  id: string;
  label: string;
  image: string;
  bounds: [number, number, number, number];
  source_crs: string | null;
  display_crs: string;
  preview_size: [number, number];
}

export interface AnalysisResult {
  query: string;
  answer: string;
  layers: string[];
  counts: Record<string, number>;
  feature_collection: GeoJSON.FeatureCollection;
  provenance: Record<string, unknown>;
  limitations: string[];
}

export interface GuidanceResult {
  answer: string;
  language: string;
  citations: Array<{
    source_key: string;
    page?: number;
    location?: string;
    excerpt?: string;
    score?: number;
  }>;
  service: string;
}

export interface RiskAssessmentResponse {
  request_id: string;
  location: { village?: string | null; district?: string | null; state?: string | null; latitude: number; longitude: number };
  hazard: string;
  risk_assessment: {
    risk_level: string;
    risk_score: number | null;
    affected_area_sq_km: number | null;
    methodology_version: string | null;
    contributing_factors: string[];
    inputs: Record<string, unknown>;
  };
  exposure: {
    properties_at_risk: number | null;
    population_at_risk: number | null;
    population_in_analysis_area: number | null;
    affected_population_percentage: number | null;
    roads_at_risk: number | null;
    critical_assets_at_risk: number | null;
    details: Record<string, unknown>;
  } | null;
  recommendations: Array<{ action: string; priority: string; rationale?: string | null }>;
  map_data: GeoJSON.FeatureCollection;
  explanation: string | null;
}

export interface SystemStatus {
  api: string;
  guidance: { status: string; details?: { collection_count?: number; embedding_provider?: string; answer_provider?: string } | null };
  postgis: { status: string };
  spatial_provider: string;
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (!(init?.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail || `Request failed (${response.status})`);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export interface RagDocument {
  document_id: string;
  filename: string;
  status: 'queued' | 'processing' | 'ready' | 'failed' | string;
  metadata: { district?: string; disaster_type?: string };
  error?: string | null;
  created_at: string;
}

export interface RagIngestionJob {
  job_id: string;
  document_id: string;
  status: string;
  attempts: number;
  error?: string | null;
}

export function formatNumber(value: number | null | undefined) {
  if (value == null) return '—';
  return new Intl.NumberFormat('en-IN', { maximumFractionDigits: 1 }).format(value);
}

