// See https://svelte.dev/docs/kit/types#app.d.ts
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

	namespace App {
		// interface Error {}
		// interface Locals {}
		// interface PageData {}
		// interface PageState {}
		// interface Platform {}
	}
}

export {};
