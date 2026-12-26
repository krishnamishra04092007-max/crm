export type DataMode = 'mock' | 'api';

const rawMode = (import.meta.env.VITE_DATA_MODE ?? 'mock').toLowerCase();

export const DATA_MODE: DataMode = rawMode === 'api' ? 'api' : 'mock';
export const IS_API_MODE = DATA_MODE === 'api';

const rawBase = import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000/api';
export const API_BASE_URL = rawBase.replace(/\/+$/, '');
