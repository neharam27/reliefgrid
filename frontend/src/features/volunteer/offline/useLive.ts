import { liveQuery } from 'dexie'
import { useEffect, useState, type DependencyList } from 'react'
import { db } from '@/lib/db'

/** The result of a database query, kept current as the database changes. */
export function useLive<T>(query: () => Promise<T>, deps: DependencyList): T | undefined {
  const [value, setValue] = useState<T>()
  useEffect(() => {
    const subscription = liveQuery(query).subscribe({ next: setValue })
    return () => subscription.unsubscribe()
    // eslint-disable-next-line react-hooks/exhaustive-deps -- the caller lists what matters
  }, deps)
  return value
}

export const useTasks = () => useLive(() => db.tasks.toArray(), [])

export const useOutbox = () => useLive(() => db.outbox.orderBy('client_time').toArray(), [])
