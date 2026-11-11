/** Bounded document history; consecutive edits to one control form one step. */
export class DocumentHistory<T> {
  private entries: string[] = []
  private cursor = -1
  private group = ''
  private lastAt = 0
  constructor(private capacity = 80) {}
  reset(value: T) { this.entries = [JSON.stringify(value)]; this.cursor = 0; this.group = ''; this.lastAt = 0 }
  record(value: T, group = '', at = Date.now()) {
    const text = JSON.stringify(value)
    if (this.entries[this.cursor] === text) return
    const merge = group && group === this.group && at - this.lastAt < 800 && this.cursor > 0 && !this.canRedo
    this.entries = this.entries.slice(0, this.cursor + 1)
    if (merge) this.entries[this.cursor] = text
    else { this.entries.push(text); this.cursor++ }
    if (this.entries.length > this.capacity) { this.entries.shift(); this.cursor-- }
    this.group = group; this.lastAt = at
  }
  get canUndo() { return this.cursor > 0 }
  get canRedo() { return this.cursor + 1 < this.entries.length }
  undo(): T | undefined { if (!this.canUndo) return; this.group = ''; return JSON.parse(this.entries[--this.cursor]!) as T }
  redo(): T | undefined { if (!this.canRedo) return; this.group = ''; return JSON.parse(this.entries[++this.cursor]!) as T }
}
