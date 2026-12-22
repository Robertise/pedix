import { useCallback } from 'react'
import { useTranslation } from 'react-i18next'
import { URGENCY_LEVELS } from '../Chat/urgency'
import { TYPE_COLOR, labelOf } from './graphModel'

/**
 * Name of a node as the rest of the app says it: care levels use the words of the chat, sources a short name
 * ("WHO IMCI 2014"; the panel shows the full title). Everything else is the label from the ontology.
 */
export function useNodeName() {
  const { t, i18n } = useTranslation()
  const lang = i18n.language === 'vi' ? 'vi' : 'en'
  return useCallback((node) => {
    if (node.type === 'UrgencyLevel') return t(`urgency.${node.value}`, { defaultValue: labelOf(node, lang) })
    if (node.type === 'EvidenceSource') return t(`ontology.source.${node.id.replace('PO:', '')}`, { defaultValue: labelOf(node, lang) })
    return labelOf(node, lang)
  }, [t, lang])
}

/** CSS colour of a node. Care levels have the colours they have in an answer; the other types their own. */
export const cssColorOf = (node) => (node.type === 'UrgencyLevel'
  ? `var(--color-${node.value.replace('_', '-')})`
  : TYPE_COLOR[node.type] || '#888')

/** The five level colours side by side, for the legend entry that stands for all of them. */
export const LEVELS_GRADIENT = `linear-gradient(90deg, ${URGENCY_LEVELS
  .map((level, i) => `var(--color-${level.replace('_', '-')}) ${i * 20}% ${i * 20 + 20}%`).join(', ')})`
