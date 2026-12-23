import { useEffect, useRef, useState, type RefObject } from 'react'

/** Track an element's width so charts can be drawn at their real pixel size. */
export function useWidth<T extends HTMLElement>(): [RefObject<T | null>, number] {
  const ref = useRef<T>(null)
  const [width, setWidth] = useState(0)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    const watch = new ResizeObserver(([entry]) => setWidth(Math.floor(entry!.contentRect.width)))
    watch.observe(el)
    return () => watch.disconnect()
  }, [])
  return [ref, width]
}
