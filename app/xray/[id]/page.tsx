'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { useParams } from 'next/navigation';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import { XRayView } from '@/components/xray-view';
import { formatDate } from '@/lib/format';
import type { XRayRecord } from '@/lib/validations';
import type { LiveClaim } from '@/lib/use-xray-stream';
import { ArrowLeft } from 'lucide-react';

export default function XRayReportPage() {
  const { id } = useParams<{ id: string }>();
  const [record, setRecord] = useState<XRayRecord | null>(null);
  const [missing, setMissing] = useState(false);

  useEffect(() => {
    fetch(`/api/xray/${id}`)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error('not found'))))
      .then(setRecord)
      .catch(() => setMissing(true));
  }, [id]);

  if (missing) {
    return (
      <div className="mx-auto max-w-xl px-4 py-24 text-center">
        <p className="mb-6 font-serif text-2xl">This scan no longer exists.</p>
        <Button asChild>
          <Link href="/xray">Scan an article</Link>
        </Button>
      </div>
    );
  }
  if (!record) {
    return (
      <div className="mx-auto max-w-6xl space-y-6 px-4 py-10 sm:px-6">
        <Skeleton className="h-12 w-2/3" />
        <Skeleton className="h-16 w-48" />
        <Skeleton className="h-96 w-full" />
      </div>
    );
  }

  const claims: LiveClaim[] = record.claims.map((c) => ({ ...c, status: 'done' }));
  return (
    <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6">
      <XRayView
        article={{ title: record.title, url: record.url, text: record.text, truncated: record.truncated }}
        claims={claims}
        summary={record.summary}
        running={false}
        stages={{ fetch: 'done', extract: 'done', check: 'done' }}
        heade÷n¸¶‰žËkºwµçr delayDuration={150}>
      <div className="mx-auto max-w-3xl space-y-10">
        <div className="flex items-center justify-between gap-4 text-sm">
          <span className="flex items-center gap-2 text-muted-foreground">
            {running ? (
              <>
                <span className="relative flex h-2 w-2">
                  <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-destructive opacity-70" />
                  <span className="relative inline-flex h-2 w-2 rounded-full bg-destructive" />
                </span>
                Live
              </>
            ) : state.status === 'done' ? (
              'Done'
            ) : (
              'Stopped'
            )}
            <span className="tabular-nums">{fmt(state.done ? state.done.elapsedMs : elapsed)}</span>
          </span>
          {running ? (
            <Button variant="ghost" size="sm" onClick={onCancel}>
              Cancel
            </Button>
          ) : (
            <Button variant="outline" size="sm" onClick={onReset}>
              New check
            </Button>
          )}
        </div>

        <header className="space-y-6">
          <h1 className="font-serif text-3xl font-medium leading-snug tracking-tight sm:text-4xl">
            <span className={cn('transition-[background-image]', final ? final.mark : running ? 'mark-pending' : '')}>{claim}</span>
          </h1>
          {final && state.done ? (
            <div className="animate-in fade-in flex flex-wrap items-center gap-x-6 gap-y-3 duration-500">
              <span className={cn('font-serif text-3xl', final.color)}>{final.word}</span>
              <span className="text-sm text-muted-foreground">{Math.round(state.done.confidence * 100)}% confidence</span>
              <Button asChild size="sm" className="ml-auto">
                <Link href={`/analysis/${state.done.id}`}>Open report</Link>
              </Button>
            </div>
          ) : (
            <div className="space-y-2">
              <Steps state={state} />
              {running && state.activity && <p className="truncate text-sm text-muted-foreground">{state.activity}</p>}
            </div>
          )}
        </header>

        {state.notices.map((n, i) => (
          <p key={i} className={cn('border-l-2 pl-3 text-sm', n.level === 'error' ? 'border-destructive text-destructive' : 'border-warning text-warning')}>
            {n.message}
          </p>
        ))}
        {state.status === 'error' && <p className="border-l-2 border-destructive pl-3 text-sm text-destructive">{state.error}</p>}

        {debateIdx.length > 0 && (
          <section className="space-y-4">
            <h2 className="font-serif text-2xl">Debate</h2>
            <div className="divide-y rounded-2xl border bg-card">
              {debateIdx.map((i) => (
                <div key={i} className="p-6 sm:p-8">
                  <LiveDebateView d={state.debates[i]} fallback={state.verdicts[i]} showClaim={(state.subclaims.length || debateIdx.length) > 1} />
                </div>
              ))}
            </div>
          </section>
        )}

        {state.log.length > 0 && (
          <details className="text-sm">
            <summary className="cursor-pointer select-none text-muted-foreground hover:text-foreground">Activity</summary>
            <ol className="mt-3 space-y-1">
              {state.log.map((l, i) => (
                <li key={i} className={cn('grid grid-cols-[3rem_1fr] gap-2', LOG_TONE[l.tone] ?? 'text-muted-foreground')}>
                  <span className="tabular-nums text-muted-foreground/70">{fmt(l.t - state.startedAt)}</span>
                  <span className="break-words">{l.text}</span>
                </li>
              ))}
            </ol>
          </details>
        )}
      </div>
    </TooltipProvider>
  );
}
