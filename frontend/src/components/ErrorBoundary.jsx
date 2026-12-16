import { Component } from 'react'

export default class ErrorBoundary extends Component {
  constructor(props) {
    super(props)
    this.state = { hasError: false, message: '' }
  }

  static getDerivedStateFromError(error) {
    return {
      hasError: true,
      message: error?.message || 'An unexpected rendering error occurred.',
    }
  }

  componentDidCatch(error, info) {
    console.error('UI ErrorBoundary caught:', error, info)
  }

  render() {
    if (this.state.hasError) {
      return (
        <div
          style={{
            minHeight: '100vh',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            padding: 24,
            background: 'var(--bg)',
            color: 'var(--text)',
          }}
        >
          <div className="panel" role="alert" style={{ maxWidth: 480, padding: 28, textAlign: 'center' }}>
            <div style={{ fontSize: 38, marginBottom: 12 }}>🛰️</div>
            <div
              style={{
                fontFamily: 'Orbitron',
                fontSize: 16,
                color: 'var(--danger)',
                letterSpacing: 2,
                marginBottom: 10,
              }}
            >
              SYSTEM RECOVERY
            </div>
            <div
              style={{
                fontFamily: 'Share Tech Mono',
                fontSize: 12,
                color: 'var(--dim)',
                lineHeight: 1.6,
                marginBottom: 20,
              }}
            >
              {this.state.message}
            </div>
            <div style={{ display: 'flex', gap: 10, justifyContent: 'center', flexWrap: 'wrap' }}>
              <button
                type="button"
                className="btn-heat"
                onClick={() => window.location.reload()}
              >
                RELOAD
              </button>
              <button
                type="button"
                className="btn-accent"
                onClick={() => {
                  window.location.assign('/')
                }}
              >
                RETURN HOME
              </button>
            </div>
          </div>
        </div>
      )
    }

    return this.props.children
  }
}
