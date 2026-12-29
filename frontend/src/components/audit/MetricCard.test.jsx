import React from 'react'
import { describe, it, expect } from 'vitest'
import { render, screen } from '@testing-library/react'
import MetricCard from './MetricCard'

const baseMetric = {
  id: 1,
  name: 'Total Revenue',
  value: 383_285_000_000,
  original_value: 383_285_000_000,
  unit: 'USD',
  period: 'September 30, 2023',
  confidence_score: 0.96,
  status: 'AUTO_VERIFIED',
  source_snippet: 'Total net sales were $383,285 million.',
  validation_notes: null,
}

describe('MetricCard', () => {
  it('shows the period and the extracted value', () => {
    render(<MetricCard metric={baseMetric} />)
    expect(screen.getByText('Total Revenue')).toBeInTheDocument()
    expect(screen.getByText('$383.29 Billion')).toBeInTheDocument()
    expect(screen.getByText('Period: September 30, 2023')).toBeInTheDocument()
    expect(screen.queryByText(/Original:/)).not.toBeInTheDocument()
  })

  it('distinguishes a corrected value from the original extracted value', () => {
    render(
      <MetricCard
        metric={{
          ...baseMetric,
          value: 384_000_000_000,
          original_value: 383_285_000_000,
          status: 'MANUALLY_EDITED',
        }}
      />,
    )
    expect(screen.getByText('$384.00 Billion')).toBeInTheDocument()
    expect(screen.getByText('Original: $383.29 Billion')).toBeInTheDocument()
    expect(screen.getByText('Auditor Edited')).toBeInTheDocument()
  })

  it('keeps the corrected-original marker after the metric is approved', () => {
    render(
      <MetricCard
        metric={{
          ...baseMetric,
          value: 384_000_000_000,
          original_value: 383_285_000_000,
          status: 'APPROVED',
        }}
      />,
    )
    expect(screen.getByText('$384.00 Billion')).toBeInTheDocument()
    expect(screen.getByText('Original: $383.29 Billion')).toBeInTheDocument()
    expect(screen.getByText('Auditor Edited')).toBeInTheDocument()
  })

  it('shows the exact original when compact rounding would hide a correction', () => {
    render(
      <MetricCard
        metric={{
          ...baseMetric,
          value: 478_835_000_000,
          original_value: 478_834_000_000,
          status: 'MANUALLY_EDITED',
        }}
      />,
    )
    expect(screen.getByText('$478.83 Billion')).toBeInTheDocument()
    expect(
      screen.getByText('Original: $478,834,000,000'),
    ).toBeInTheDocument()
  })

  it('formats per-share metrics without applying monetary scaling', () => {
    render(
      <MetricCard
        metric={{
          ...baseMetric,
          name: 'Diluted EPS',
          value: 6.13,
          original_value: 6.13,
          unit: 'USD/share',
          period: 'FY2023',
        }}
      />,
    )
    expect(screen.getByText('$6.13')).toBeInTheDocument()
    expect(screen.getByText('USD/share')).toBeInTheDocument()
  })
})
