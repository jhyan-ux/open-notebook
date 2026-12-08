'use client'

import { Checkbox } from '@/components/ui/checkbox'
import { Label } from '@/components/ui/label'
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group'
import { forkText, type ForkStringKey } from '@/lib/fork-strings'
import { useTranslation } from '@/lib/hooks/use-translation'
import { EDGE_KINDS, type GraphLevel } from '@/lib/types/brain-graph'

const KIND_LABEL: Record<(typeof EDGE_KINDS)[number], ForkStringKey> = {
  related: 'graphKindRelated',
  contradicts: 'graphKindContradicts',
  extends: 'graphKindExtends',
}

const LEVELS: Array<{ value: GraphLevel; label: ForkStringKey }> = [
  { value: 'chunk', label: 'graphLevelChunk' },
  { value: 'doc', label: 'graphLevelDoc' },
]

interface GraphFiltersProps {
  notebookOptions: string[]
  notebooks: string[]
  kinds: string[]
  minScore: number
  pendingOnly: boolean
  level: GraphLevel
  onNotebooks: (notebooks: string[]) => void
  onKinds: (kinds: string[]) => void
  onMinScore: (score: number) => void
  onPendingOnly: (pendingOnly: boolean) => void
  onLevel: (level: GraphLevel) => void
}

function toggle(values: string[], value: string, checked: boolean): string[] {
  if (checked) return values.includes(value) ? values : [...values, value]
  return values.filter((item) => item !== value)
}

export function GraphFilters({
  notebookOptions,
  notebooks,
  kinds,
  minScore,
  pendingOnly,
  level,
  onNotebooks,
  onKinds,
  onMinScore,
  onPendingOnly,
  onLevel,
}: GraphFiltersProps) {
  const { language } = useTranslation()
  const text = (key: ForkStringKey) => forkText(language, key)
  const chunkLevel = level === 'chunk'

  return (
    <div className="space-y-4">
      <fieldset className="space-y-2" data-testid="graph-level">
        <legend className="text-sm font-medium text-foreground">{text('graphFilterLevel')}</legend>
        <RadioGroup
          value={level}
          onValueChange={(value) => {
            if (value === 'doc' || value === 'chunk') onLevel(value)
          }}
          className="gap-2"
        >
          {LEVELS.map((item) => (
            <div key={item.value} className="flex items-center gap-2">
              <RadioGroupItem value={item.value} id={`graph-level-${item.value}`} />
              <Label htmlFor={`graph-level-${item.value}`} className="font-normal">
                {text(item.label)}
              </Label>
            </div>
          ))}
        </RadioGroup>
      </fieldset>

      <fieldset className="space-y-2">
        <legend className="text-sm font-medium text-foreground">{text('graphFilterNotebooks')}</legend>
        <p className="text-xs text-muted-foreground">{text('graphFilterNotebooksHint')}</p>
        {notebookOptions.length === 0 ? (
          <p className="text-sm text-muted-foreground">{text('graphNotebookUnknown')}</p>
        ) : (
          notebookOptions.map((name) => {
            const label = name || text('graphNotebookUnknown')
            return (
              <label key={name || 'empty'} className="flex items-center gap-2 text-sm text-foreground">
                <Checkbox
                  checked={notebooks.includes(name)}
                  onCheckedChange={(value) => onNotebooks(toggle(notebooks, name, value === true))}
                  aria-label={label}
                />
                <span>{label}</span>
              </label>
            )
          })
        )}
      </fieldset>

      {chunkLevel ? null : (
        <fieldset className="space-y-2">
          <legend className="text-sm font-medium text-foreground">{text('graphFilterKinds')}</legend>
          {EDGE_KINDS.map((kind) => (
            <label key={kind} className="flex items-center gap-2 text-sm text-foreground">
              <Checkbox
                checked={kinds.includes(kind)}
                onCheckedChange={(value) => onKinds(toggle(kinds, kind, value === true))}
                aria-label={text(KIND_LABEL[kind])}
              />
              <span>{text(KIND_LABEL[kind])}</span>
            </label>
          ))}
        </fieldset>
      )}

      <label className="block space-y-1 text-sm text-foreground">
        <span className="flex items-center justify-between gap-3">
          <span>{text('graphFilterScore')}</span>
          <span className="font-mono text-xs text-muted-foreground">{minScore.toFixed(2)}</span>
        </span>
        <input
          type="range"
          min={0}
          max={1}
          step={0.01}
          value={minScore}
          aria-label={text('graphFilterScore')}
          data-testid="graph-min-score"
          onChange={(event) => {
            const next = Number(event.target.value)
            if (Number.isFinite(next)) onMinScore(next)
          }}
          className="w-full"
        />
      </label>

      {chunkLevel ? null : (
        <label className="flex items-center gap-2 text-sm text-foreground">
          <Checkbox
            checked={pendingOnly}
            onCheckedChange={(value) => onPendingOnly(value === true)}
            aria-label={text('graphFilterPending')}
          />
          <span>{text('graphFilterPending')}</span>
        </label>
      )}
    </div>
  )
}
