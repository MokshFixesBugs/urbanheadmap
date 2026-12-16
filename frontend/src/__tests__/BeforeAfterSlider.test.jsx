import { describe, it, expect, vi } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import BeforeAfterSlider from '../components/BeforeAfterSlider'

vi.mock('react-leaflet', () => ({
  MapContainer: ({ children }) => <div data-testid="mock-map">{children}</div>,
  TileLayer: ({ url }) => <div data-testid="mock-tile" data-url={url} />,
}))

describe('BeforeAfterSlider', () => {
  const defaultProps = {
    cityName: 'Bokaro',
    lat: 23.6693,
    lng: 86.1511,
    tileUrls: {
      before_tile_url: 'https://example.com/before/{z}/{x}/{y}.png',
      after_tile_url: 'https://example.com/after/{z}/{x}/{y}.png',
    },
    tileVis: {
      before_period: '2015–2017',
      after_period: '2024–2026',
      baseline_lst: 33.72,
      current_lst: 32.14,
      decade_delta_c: -1.58,
    },
  }

  it('isolates Leaflet stacking contexts so after-layer and divider render above before-layer', () => {
    render(<BeforeAfterSlider {...defaultProps} />)

    const slider = screen.getByRole('slider')
    const beforeLayer = screen.getByTestId('before-layer')
    const afterLayer = screen.getByTestId('after-layer')
    const divider = screen.getByTestId('swipe-divider')

    expect(slider.style.isolation).toBe('isolate')
    expect(Number(beforeLayer.style.zIndex)).toBeGreaterThan(0)
    expect(Number(afterLayer.style.zIndex)).toBeGreaterThan(Number(beforeLayer.style.zIndex))
    expect(Number(divider.style.zIndex)).toBeGreaterThan(Number(afterLayer.style.zIndex))
    expect(afterLayer.style.clipPath).toMatch(/^inset\(0(?:px)? 0(?:px)? 0(?:px)? 50%\)$/)
    expect(divider.style.left).toBe('50%')
  })

  it('updates clipPath and divider position on mouse drag, window drag, and keyboard input', () => {
    render(<BeforeAfterSlider {...defaultProps} />)

    const slider = screen.getByRole('slider')
    const afterLayer = screen.getByTestId('after-layer')
    const divider = screen.getByTestId('swipe-divider')

    vi.spyOn(slider, 'getBoundingClientRect').mockReturnValue({
      left: 100,
      top: 0,
      width: 500,
      height: 320,
      right: 600,
      bottom: 320,
      x: 100,
      y: 0,
      toJSON: () => {},
    })

    // Right-click should not move slider
    fireEvent.mouseDown(slider, { button: 2, clientX: 200 })
    expect(slider).toHaveAttribute('aria-valuenow', '50')

    // Left-click drag to 20% (100 + 0.2 * 500 = 200)
    fireEvent.mouseDown(slider, { button: 0, clientX: 200 })
    expect(slider).toHaveAttribute('aria-valuenow', '20')
    expect(afterLayer.style.clipPath).toMatch(/^inset\(0(?:px)? 0(?:px)? 0(?:px)? 20%\)$/)
    expect(divider.style.left).toBe('20%')

    // Continue dragging via window mousemove (even after cursor leaves container bounds)
    fireEvent.mouseMove(window, { clientX: 500 })
    expect(slider).toHaveAttribute('aria-valuenow', '80')
    expect(afterLayer.style.clipPath).toMatch(/^inset\(0(?:px)? 0(?:px)? 0(?:px)? 80%\)$/)

    // Clamps to [5, 95]
    fireEvent.mouseMove(window, { clientX: 999 })
    expect(slider).toHaveAttribute('aria-valuenow', '95')

    // Stops dragging on window mouseup
    fireEvent.mouseUp(window)
    fireEvent.mouseMove(window, { clientX: 150 })
    expect(slider).toHaveAttribute('aria-valuenow', '95')

    // Keyboard navigation
    fireEvent.keyDown(slider, { key: 'ArrowLeft' })
    expect(slider).toHaveAttribute('aria-valuenow', '93')
    fireEvent.keyDown(slider, { key: 'Home' })
    expect(slider).toHaveAttribute('aria-valuenow', '5')
    fireEvent.keyDown(slider, { key: 'ArrowRight' })
    expect(slider).toHaveAttribute('aria-valuenow', '7')
    fireEvent.keyDown(slider, { key: 'End' })
    expect(slider).toHaveAttribute('aria-valuenow', '95')
  })

  it('supports touch drag via window touchmove and touchend', () => {
    render(<BeforeAfterSlider {...defaultProps} />)

    const slider = screen.getByRole('slider')
    vi.spyOn(slider, 'getBoundingClientRect').mockReturnValue({
      left: 0,
      top: 0,
      width: 400,
      height: 320,
      right: 400,
      bottom: 320,
      x: 0,
      y: 0,
      toJSON: () => {},
    })

    fireEvent.touchStart(slider, { touches: [{ clientX: 120 }] })
    expect(slider).toHaveAttribute('aria-valuenow', '30')

    fireEvent.touchMove(window, { touches: [{ clientX: 280 }] })
    expect(slider).toHaveAttribute('aria-valuenow', '70')

    fireEvent.touchEnd(window)
    fireEvent.touchMove(window, { touches: [{ clientX: 40 }] })
    expect(slider).toHaveAttribute('aria-valuenow', '70')
  })
})
