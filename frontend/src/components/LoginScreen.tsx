import React, { useEffect, useRef, useState } from 'react';
import axios from 'axios';
import {
    Alert,
    Box,
    Card,
    CardContent,
    CircularProgress,
    Typography,
} from '@mui/material';
import LockOutlinedIcon from '@mui/icons-material/LockOutlined';
import { API_BASE_URL } from '../utils/formatting';

interface GoogleCredentialResponse {
    credential?: string;
}

interface GoogleAccountsId {
    initialize: (config: {
        client_id: string;
        callback: (response: GoogleCredentialResponse) => void;
    }) => void;
    renderButton: (
        parent: HTMLElement,
        options: {
            theme?: string;
            size?: string;
            shape?: string;
            width?: number;
            text?: string;
        }
    ) => void;
}

declare global {
    interface Window {
        google?: {
            accounts?: {
                id?: GoogleAccountsId;
            };
        };
    }
}

interface LoginScreenProps {
    googleClientId: string;
    initialError?: string;
    onAuthenticated: (email: string) => void;
}

export const LoginScreen: React.FC<LoginScreenProps> = ({
    googleClientId,
    initialError = '',
    onAuthenticated,
}) => {
    const buttonRef = useRef<HTMLDivElement>(null);
    const [submitting, setSubmitting] = useState(false);
    const [scriptReady, setScriptReady] = useState(false);
    const [error, setError] = useState(initialError);

    useEffect(() => {
        setError(initialError);
    }, [initialError]);

    useEffect(() => {
        if (!googleClientId) {
            setError('Google Sign-In is not configured on this server.');
            return;
        }

        const existingScript = document.querySelector<HTMLScriptElement>(
            'script[src="https://accounts.google.com/gsi/client"]'
        );

        const handleLoad = () => setScriptReady(true);

        if (window.google?.accounts?.id) {
            setScriptReady(true);
            return;
        }

        if (existingScript) {
            existingScript.addEventListener('load', handleLoad);
            return () => existingScript.removeEventListener('load', handleLoad);
        }

        const script = document.createElement('script');
        script.src = 'https://accounts.google.com/gsi/client';
        script.async = true;
        script.defer = true;
        script.onload = handleLoad;
        script.onerror = () => setError('Failed to load Google Sign-In. Please refresh and try again.');
        document.head.appendChild(script);

        return () => {
            script.onload = null;
            script.onerror = null;
        };
    }, [googleClientId]);

    useEffect(() => {
        if (!scriptReady || !googleClientId || !buttonRef.current || !window.google?.accounts?.id) {
            return;
        }

        const handleCredential = async (response: GoogleCredentialResponse) => {
            if (!response.credential) {
                setError('Google Sign-In did not return a credential.');
                return;
            }
            setSubmitting(true);
            setError('');
            try {
                const res = await axios.post<{ email: string }>(
                    `${API_BASE_URL}/auth/google`,
                    { credential: response.credential },
                    { withCredentials: true }
                );
                onAuthenticated(res.data.email);
            } catch (err: unknown) {
                if (axios.isAxiosError(err)) {
                    const detail = err.response?.data?.detail;
                    setError(typeof detail === 'string' ? detail : 'Sign-in failed.');
                } else {
                    setError('Sign-in failed. Please try again.');
                }
            } finally {
                setSubmitting(false);
            }
        };

        buttonRef.current.replaceChildren();
        window.google.accounts.id.initialize({
            client_id: googleClientId,
            callback: handleCredential,
        });
        window.google.accounts.id.renderButton(buttonRef.current, {
            theme: 'filled_black',
            size: 'large',
            shape: 'pill',
            width: 280,
            text: 'signin_with',
        });
    }, [scriptReady, googleClientId, onAuthenticated]);

    return (
        <Box sx={{ display: 'flex', flexDirection: 'column', alignItems: 'center', py: 6 }}>
            <Card
                sx={{
                    width: '100%',
                    maxWidth: 400,
                    background: 'linear-gradient(135deg, #1e1e1e 0%, #261a36 100%)',
                    border: '1px solid #443360',
                    borderRadius: 3,
                    boxShadow: '0 12px 36px rgba(0, 0, 0, 0.45)',
                }}
            >
                <CardContent sx={{ p: 4, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 2.5, textAlign: 'center' }}>
                    <Box
                        sx={{
                            width: 56,
                            height: 56,
                            borderRadius: '50%',
                            bgcolor: 'rgba(187, 134, 252, 0.15)',
                            border: '1px solid rgba(187, 134, 252, 0.35)',
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'center',
                        }}
                    >
                        <LockOutlinedIcon sx={{ color: 'primary.main', fontSize: 28 }} />
                    </Box>

                    <Box>
                        <Typography variant="h5" sx={{ fontWeight: 'bold', mb: 0.75 }}>
                            Sign in to Connections
                        </Typography>
                        <Typography variant="body2" color="text.secondary">
                            Use an authorized Google account to create puzzles, play, and track your stats.
                        </Typography>
                    </Box>

                    {error && (
                        <Alert severity="error" sx={{ width: '100%', textAlign: 'left' }}>
                            {error}
                        </Alert>
                    )}

                    <Box sx={{ minHeight: 48, display: 'flex', alignItems: 'center', justifyContent: 'center', mt: 1 }}>
                        {submitting ? (
                            <CircularProgress size={28} />
                        ) : (
                            <div ref={buttonRef} />
                        )}
                    </Box>
                </CardContent>
            </Card>
        </Box>
    );
};
