import { createContext, useContext } from 'react'
import { Sparkline } from '@/components/Sparkline'

type Sparks = {
  span: [number, number]
  get: (house: number, sku: number) => [number, number][] | undefined
  /** The house of rows that do not name one (the Market page shows one house). */
  house?: number | null
}

/** The 7-day lines of the rows on screen (`useSparks`), for the table cells below. */
export const SparkContext = createContext<Sparks | null>(null)

/** A table cell's 7-day price line. */
export function SparkCell({ house: own, sku }: { house?: number; sku: number }) {
  const sparks = useContext(SparkContext)
  const house = own ?? sparks?.house
  return <Sparkline points={house != null ? sparks?.get(house, sku) : undefined} span={sparks?.span} width={76} height={26} className="inline-block align-middle" />
}
