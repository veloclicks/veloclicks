'use client';
import { useEffect } from 'react';
import { useRouter, usePathname } from 'next/navigation';
import { Activity, RefreshCw, User, LogOut, Brain } from 'lucide-react';
import { useAuth } from '../contexts/AuthContext';
import { useActivitySync } from '../contexts/ActivitySyncContext';

const Navigation = () => {
  const router = useRouter();
  const pathname = usePathname();
  const { isAuthenticated, user, logout, isDemoMode } = useAuth();
  const sync = useActivitySync();
  const isProgressive = sync?.enabled;
  const syncing = isProgressive ? sync.starting || sync.status?.syncing : false;
  const reconnect = isProgressive && sync.status?.reconnect;

  // Check for auth token or demo mode on mount - redirect to login if neither found
  useEffect(() => {
    const token = localStorage.getItem('authToken');
    const demoMode = localStorage.getItem('demoMode') === 'true';

    if (!token && !demoMode) {
      router.push('/login');
      return;
    }
  }, [router]);

  const colors = {
    background: 'hsl(210, 10%, 15%)',
    card: 'hsl(210, 10%, 20%)',
    foreground: 'hsl(210, 25%, 96.5%)',
    primary: 'hsl(207, 44%, 49%)',
    muted: 'hsl(210, 10%, 25%)',
    mutedForeground: 'hsl(210, 15%, 65%)',
    border: 'hsl(210, 10%, 30%)',
  };

  const isActive = (path) => pathname === path;

  const handleLogout = () => {
    logout();
    router.push('/login');
  };

  return (
    <div className="shadow-lg" style={{ backgroundColor: colors.card, borderBottom: `1px solid ${colors.border}` }}>
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="flex justify-between items-center py-4">
          <div className="flex items-center space-x-8">
            <div className="flex items-center space-x-3">
              <div className="w-8 h-8 rounded-lg flex items-center justify-center" style={{ backgroundColor: colors.primary }}>
                <Activity className="h-5 w-5 text-white" />
              </div>
              <span className="text-xl font-bold" style={{ color: colors.foreground }}>Veloclicks</span>
            </div>
            
            <nav className="flex space-x-6">
              <button 
                className="px-3 py-2 rounded-lg text-sm font-medium transition-colors hover:opacity-80"
                style={isActive('/activities') ? { 
                  backgroundColor: colors.primary, 
                  color: 'white'
                } : { color: colors.mutedForeground }}
                onClick={() => router.push('/activities')}
              >
                Activities
              </button>
              
              {syncing && (
                <span role="status" className="px-3 py-2 text-sm flex items-center gap-2"
                  style={{ color: colors.mutedForeground }}>
                  <RefreshCw className="h-4 w-4 animate-spin" />
                  Synchronising…
                </span>
              )}

              {reconnect && (
                <button type="button" onClick={() => router.push('/profile/strava-connect')}
                  className="px-3 py-2 text-sm underline" style={{ color: colors.foreground }}>
                  Reconnect Strava
                </button>
              )}
              {isProgressive && !reconnect && !syncing && sync.status?.error && (
                <span role="status" className="self-center text-sm" style={{ color: colors.foreground }}>
                  Sync failed
                </span>
              )}

              <button
                className="px-3 py-2 rounded-lg text-sm font-medium transition-colors hover:opacity-80"
                style={isActive('/visualizations') ? {
                  backgroundColor: colors.primary,
                  color: 'white'
                } : { color: colors.mutedForeground }}
                onClick={() => router.push('/visualizations')}
              >
                Visualizations
              </button>

              {/* <button
                className="px-3 py-2 rounded-lg text-sm font-medium transition-colors hover:opacity-80 flex items-center space-x-2"
                style={isActive('/ai-insights') ? {
                  backgroundColor: colors.primary,
                  color: 'white'
                } : { color: colors.mutedForeground }}
                onClick={() => router.push('/ai-insights')}
              >
                <Brain className="h-4 w-4" />
                <span>AI Insights</span>
              </button> */}

            </nav>
          </div>
          
          <div className="flex items-center space-x-3">
            {true && (
              <>
                <div className="flex items-center space-x-2">
                  {!isDemoMode && (
                    <button
                      className="w-8 h-8 rounded-full flex items-center justify-center transition-colors hover:opacity-80"
                      style={{
                        backgroundColor: isActive('/profile') ? colors.primary : colors.muted
                      }}
                      onClick={() => router.push('/profile')}
                      title="Profile"
                    >
                      <User className="h-5 w-5" style={{
                        color: isActive('/profile') ? 'white' : colors.foreground
                      }} />
                    </button>
                  )}
                  {user && (
                    <span className="text-sm font-medium" style={{ color: colors.foreground }}>
                      {isDemoMode ? 'Demo User' : user.email}
                    </span>
                  )}
                </div>
                <button
                  className="w-8 h-8 rounded-full flex items-center justify-center transition-colors hover:opacity-80"
                  style={{ backgroundColor: colors.muted }}
                  onClick={handleLogout}
                  title="Logout"
                >
                  <LogOut className="h-5 w-5" style={{ color: colors.foreground }} />
                </button>
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};

export default Navigation;
