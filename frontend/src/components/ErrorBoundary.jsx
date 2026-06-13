import { Component } from "react";
import { AlertTriangle, RefreshCw } from "lucide-react";

export default class ErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { error: null };
  }

  static getDerivedStateFromError(error) {
    return { error };
  }

  componentDidCatch(error, info) {
    console.error("[ErrorBoundary]", error, info);
  }

  render() {
    if (this.state.error) {
      return (
        <div className="flex flex-col items-center justify-center min-h-[200px] gap-3 p-8"
          data-testid="error-boundary-fallback">
          <AlertTriangle className="w-8 h-8 text-destructive" />
          <p className="font-mono text-sm font-semibold">Something went wrong</p>
          <p className="text-xs text-muted-foreground max-w-md text-center truncate">
            {this.state.error.message}
          </p>
          <button
            onClick={() => this.setState({ error: null })}
            className="inline-flex items-center gap-1 text-xs text-primary hover:underline mt-2"
            data-testid="error-boundary-retry"
          >
            <RefreshCw size={12} /> Retry
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}
