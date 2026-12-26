export type DataMode = 'mock' | 'api';

export const IS_API_MODE = import.meta.env.VITE_DATA_MODE === 'api';
export const DATA_MODE: DataMode = IS_API_MODE ? 'api' : 'mock';

const rawBase = import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8001/api/philco';
export const API_BASE_URL = rawBase.replace(/\/+$/, '');
