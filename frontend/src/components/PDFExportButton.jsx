import { useEffect, useRef, useState } from 'react'
import { downloadExportFile, downloadPdfReport, getExportUrl } from '../api/uhiService'
import { hasAnyBrowserApiKeys } from '../utils/apiKeysStorage'

/**
 * Scientific data export toolbar: GeoJSON, CSV, server-generated vector PDF report, and clean Print.
 */
export default function PDFExportButton({ city, seasonalYear = null, scenario = null }) {
  const [pdfStatus, setPdfStatus] = useState('idle') // 'idle' | 'loading' | 'done' | 'error'
  const [pdfError, setPdfError] = useState(null)
  const resetTimerRef = useRef(null)
  const controllerRef = useRef(null)

  useEffect(() => {
    return () => {
      controllerRef.current?.abort()
      if (resetTimerRef.current) clearTimeout(resetTimerRef.current)
    }
  }, [])

  const handleDownloadPdf = async () => {
    if (!city || pdfStatus === 'loading') return
    controllerRef.current?.abort()
    const controller = new AbortController()
    controllerRef.current = controller

    setPdfStatus('loading')
    setPdfError(null)

    const res = await downloadPdfReport(city, {
      year: seasonalYear,
      greenPct: scenario?.greenPct ?? 0,
      roofPct: scenario?.roofPct ?? 0,
      waterPct: scenario?.waterPct ?? 0,
      signal: controller.signal,
    })

    if (res.aborted) {
      setPdfStatus('idle')
      return
    }
    if (res.error || !res.blob) {
      setPdfStatus('error')
      setPdfError(res.message || 'Could not generate PDF report.')
      return
    }

    const blobUrl = URL.createObjectURL(res.blob)
    const link = document.createElement('a')
    link.href = blobUrl
    link.download = res.filename || 'uhi_report.pdf'
    document.body.appendChild(link)
    link.click()
    link.remove()
    setTimeout(() => URL.revokeObjectURL(blobUrl), 10000)

    setPdfStatus('done')
    if (resetTimerRef.current) clearTimeout(resetTimerRef.current)
    resetTimerRef.current = setTimeout(() => setPdfStatus('idle'), 2800)
  }

  const handlePrintReport = () => {
    const prevTitle = document.title
    const shortCity = String(city || 'City').split(',')[0].trim()
    document.title = `Urban Heat Island Assessment - ${shortCity}`
    const restoreTitle = () => {
      document.title = prevTitle
      window.removeEventListener('afterprint', restoreTitle)
    }
    window.addEventListener('afterprint', restoreTitle)
    window.print()
    // Fallback restore in environments where afterprint does not fire
    setTimeout(restoreTitle, 1500)
  }

  const pdfBtnLabel =
    pdfStatus === 'loading'
      ? '⏳ BUILDING PDF...'
      : pdfStatus === 'done'
        ? '✅ PDF SAVED'
        : '📄 DOWNLOAD PDF'

  const handleDirectExport = async (e, format) => {
    if (!hasAnyBrowserApiKeys()) return
    e.preventDefault()
    const res = await downloadExportFile(format, city)
    if (res.error || !res.blob) {
      setPdfStatus('error')
      setPdfError(res.message || `Could not download ${format.toUpperCase()} export.`)
      return
    }
    const blobUrl = URL.createObjectURL(res.blob)
    const link = document.createElement('a')
    link.href = blobUrl
    link.download = res.filename
    document.body.appendChild(link)
    link.click()
    link.remove()
    setTimeout(() => URL.revokeObjectURL(blobUrl), 10000)
  }

  return (
    <div className="no-print" style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: 4 }}>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
        <a
          href={getExportUrl('geojson', city)}
          download
          onClick={(e) => handleDirectExport(e, 'geojson')}
          className="btn-accent"
          style={{ textDecoration: 'none', padding: '8px 12px', fontSize: 10 }}
        >
          ⬇ GEOJSON
        </a>
        <a
          href={getExportUrl('csv', city)}
          download
          onClick={(e) => handleDirectExport(e, 'csv')}
          className="btn-accent"
          style={{ textDecoration: 'none', padding: '8px 12px', fontSize: 10 }}
        >
          ⬇ CSV
        </a>
        <button
          type="button"
          onClick={handlePrintReport}
          className="btn-accent"
          style={{ padding: '8px 12px', fontSize: 10 }}
          title="Print clean white-paper assessment report"
        >
          🖨️ PRINT
        </button>
        <button
          type="button"
          onClick={handleDownloadPdf}
          disabled={pdfStatus === 'loading'}
          className="btn-heat"
          style={{ padding: '8px 14px', fontSize: 10 }}
          title="Generate and download multi-page vector PDF report"
        >
          {pdfBtnLabel}
        </button>
      </div>
      {pdfStatus === 'error' && pdfError && (
        <div
          role="alert"
          style={{
            fontFamily: 'Share Tech Mono',
            fontSize: 10,
            color: 'var(--danger)',
            background: 'rgba(239,68,68,0.12)',
            border: '1px solid var(--danger)',
            borderRadius: 4,
            padding: '3px 8px',
            maxWidth: 340,
          }}
        >
          ⚠️ {pdfError}
        </div>
      )}
    </div>
  )
}
