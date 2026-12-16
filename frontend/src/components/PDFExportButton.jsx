import { getExportUrl } from '../api/uhiService'

/**
 * Scientific data export toolbar: GeoJSON, CSV, and Print/PDF report.
 */
export default function PDFExportButton({ city }) {
  const handlePrintPdf = () => {
    window.print()
  }

  return (
    <div className="no-print" style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
      <a
        href={getExportUrl('geojson', city)}
        download
        className="btn-accent"
        style={{ textDecoration: 'none', padding: '8px 12px', fontSize: 10 }}
      >
        ⬇ GEOJSON
      </a>
      <a
        href={getExportUrl('csv', city)}
        download
        className="btn-accent"
        style={{ textDecoration: 'none', padding: '8px 12px', fontSize: 10 }}
      >
        ⬇ CSV
      </a>
      <button
        type="button"
        onClick={handlePrintPdf}
        className="btn-heat"
        style={{ padding: '8px 14px', fontSize: 10 }}
      >
        📄 PRINT / PDF
      </button>
    </div>
  )
}
