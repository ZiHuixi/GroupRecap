import type { JsonValue, OutputRef } from './analysis'

export interface InstanceConfig {
  id?: string
  hidden?: boolean
  source?: OutputRef
  ops?: Record<string, JsonValue>
  options?: Record<string, JsonValue>
  span?: string
}
export interface ModuleNode extends InstanceConfig {
  module: string
  contents?: Record<string, ModuleNode>
}
export interface GroupNode {
  id?: string
  group: string
  items?: PlanNode[]
  motion?: { name?: string; sequence?: string[]; params?: Record<string, JsonValue> }
}
export type PlanNode = ModuleNode | GroupNode
export interface Plan {
  version: 5
  template: string
  mode: 'default' | 'custom'
  nodes?: PlanNode[]
  overrides?: Record<string, InstanceConfig>
}
export interface SceneInstance extends InstanceConfig {
  module: string
  payload?: Record<string, JsonValue>
  inputs?: Record<string, Record<string, JsonValue>>
  slot?: string
  slotIndex?: number
}
export interface Scene {
  id: string
  index: number
  no: string
  section: string
  sectionIndex: number
  boundary: 'inside' | 'end' | 'start' | 'cut'
  span: string
  instances: SceneInstance[]
  background?: string
  backgroundInstance?: SceneInstance
  options?: Record<string, JsonValue>
  motion: { name: string; css: string; params: Record<string, JsonValue> }
}
export interface Layout {
  version: 5
  template: string
  mode: 'default' | 'custom'
  viewport: string
  scenes: Scene[]
  issues: { id: string; code: string; message: string }[]
}
