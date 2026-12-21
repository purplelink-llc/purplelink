// oura.mjs: the one redirect address haea's Oura sign-in uses. It must match, character for character, the
// redirect URI registered with Oura and OuraConfig.redirectURI in the haea app.
export const OURA_REDIRECT_URI = "https://purplelink.llc/oauth/oura/callback";
export const HAEA_CALLBACK = "haea://oura-callback";
export const OURA_TOKEN_URL = "https://api.ouraring.com/oauth/token";
