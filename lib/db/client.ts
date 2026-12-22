import { neon } from '@neondatabase/serverless';
import { drizzle } from 'drizzle-orm/neon-http';
import * as schema from './schema';

const dbUrl = process.env.DATABASE_URL || 'postgresql://dummy:dummy@localhost:5432/dummy?sslmode=require';
export const sql = neon(dbUrl);
export const db = drizzle(sql, { schema });

// A newly attached Neon database starts empty.  Creating the small, stable
// application schema here makes a first production request safe without
// requiring someone to manually run a migration from a local machine.
let schemaReady: Promise<void> | undefined;

export function ensureDatabaseSchema(): Promise<void> {
  if (!process.env.DATABASE_URL) return Promise.resolve();
  if (schemaReady) return schemaReady;

  schemaReady = (async () => {
    await sql`
      CREATE TABLE IF NOT EXISTS analyses (
        id uuid PRIMARY KEY,
        session_id text NOT NULL,
        image_url text NOT NULL,
        claim text NOT NULL,
        language text NOT NULL,
        label text NOT NULL,
        confidence real NOT NULL,
        clip_score real NOT NULL,
        evidence_score real NOT NULL,
        credibility_score real NOT NULL,
        explanation text NOT NULL,
        evidence jsonb NOT NULL,
        latency_ms integer NOT NULL,
        verdict_mode text,
        label_probs jsonb,
        debate jsonb,
        created_at timestamp DEFAULT now() NOT NULL
      )`;
    await sql`CREATE INDEX IF NOT EXISTS idx_analyses_session_id ON analyses (session_id)`;
    await sql`
      CREATE TABLE IF NOT EXISTS xrays (
        id uuid PRIMARY KEY,
        session_id text NOT NULL,
        url text NOT NULL,
        title text NOT NULL,
        text text NOT NULL,
        truncated boolean NOT NULL DEFAULT false,
        claims jsonb NOT NULL,
        summary jsonb NOT NULL,
        latency_ms integer NOT NULL,
        created_at timestamp DEFAULT now() NOT NULL
      )`;
    await sql`CREATE INDEX IF NOT EXISTS idx_xrays_session_id ON xrays (session_id)`;
  })().catch((error) => {
    schemaReady = undefined;
    throw error;
  });

  return schemaReady;
}
