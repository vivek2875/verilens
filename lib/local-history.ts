import type { AnalysisRecord } from '@/lib/types';

const KEY = 'verilens:analysis-history:v1';

function read(): AnalysisRecord[] {
  if (typeof window === 'undefined') return [];
  try {
    const value: unknown = JSON.parse(window.localStorage.getItem(KEY) ?? '[]');
    return Array.isArray(value) ? value as AnalysisRecord[] : [];
  } catch { return []; }
}

function write(records: AnalysisRecord[]) {
  if (typeof window !== 'undefined') window.localStorage.setItem(KEY, JSON.stringify(records));
}

export function saveLocalAnalysis(record: AnalysisRecord) {
  const records = read().filter((item) => item.id !== record.id);
  records.unshift(record);
  write(records.slice(0, 100));
}
export function getLocalAnalysis(id: string) { return read().find((item) => item.id === id) ?? null; }
export function listLocalAnalyses() { return read().sort((a, b) => new Date(b.createdAt).getTime() - new Date(a.createdAt).getTime()); }
export function deleteLocalAnalysis(id: string) { write(read().filter((item) => item.id !== id)); }
