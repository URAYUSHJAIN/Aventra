import { useSyncExternalStore } from 'react'
import { isMotionReduced, subscribeMotion } from '../utils/motion'

/** True while the visitor wants less motion: the footer choice first, then the system setting. Follows changes to both. */
export const useReducedMotion = () => useSyncExternalStore(subscribeMotion, isMotionReduced)
