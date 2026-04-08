import {hostId, signInExtURL, signInURL, env} from "./config.js";
import {customisedHeader, BROWSER, BrowserType, consoleLogTypes, helperLogTypes, getSafariVersion, getRequestResourceTypes} from "./utils.js";
import { browserAPI } from "./browser-adapter.js";
import * as logger from "./logger.js";

const resourceTypes = getRequestResourceTypes(BROWSER);
const sessionRuleId1 = 1;
const sessionRuleId2 = 2;
const sessionRuleId3 = 3;
const sessionRuleId4 = 4;
const sessionRuleId5 = 5;
const safariRedirectSessionRuleId = 6;
const logoutSessionRuleId = 7;
// Function to update session rules dynamically
export function updateSessionRules(token) {
    const addCookieHeaderRule1 = {     // rule to add header
        id: sessionRuleId1,
        priority: 1,
        action: {
            type: 'modifyHeaders',
            requestHeaders: [
                {
                    header: 'cookie',
                    operation: 'set',
                    value: `${token}`
                }
            ]
        },
        condition: {
            regexFilter: `^https:\\/\\/${hostId}\\.identity\\.oraclecloud\\.com\\/oauth2\\/v1\\/authorize.*$`,
            resourceTypes: resourceTypes
        }
    };

    const addCookieHeaderRule2 = {     // rule to add header
        id: sessionRuleId2,
        priority: 1,
        action: {
            type: 'modifyHeaders',
            requestHeaders: [
                {
                    header: 'cookie',
                    operation: 'set',
                    value: `${token}`
                }
            ]
        },
        condition: {
            regexFilter: `^https:\\/\\/${hostId}\\.identity\\.oraclecloud\\.com\\/fed\\/v1\\/idp\\/initiatesso.*$`,
            resourceTypes: resourceTypes
        }
    };

    const addCookieHeaderRule3 = {     // rule to add header
        id: sessionRuleId3,
        priority: 1,
        action: {
            type: 'modifyHeaders',
            requestHeaders: [
                {
                    header: 'cookie',
                    operation: 'set',
                    value: `${token}`
                }
            ]
        },
        condition: {
            regexFilter: `^https:\\/\\/${hostId}\\.identity\\.oraclecloud\\.com\\/fed\\/v1\\/sp\\/initiatesso.*$`,
            resourceTypes: resourceTypes
        }
    };

    const addCookieHeaderRule4 = {     // rule to add header
        id: sessionRuleId4,
        priority: 1,
        action: {
            type: 'modifyHeaders',
            requestHeaders: [
                {
                    header: 'cookie',
                    operation: 'set',
                    value: `${token}`
                }
            ]
        },
        condition: {
            regexFilter: `^https:\\/\\/${hostId}\\.identity\\.oraclecloud\\.com\\/fed\\/v1\\/idp\\/sso.*$`,
            resourceTypes: resourceTypes
        }
    };

    const addCookieHeaderRule5 = {     // rule to add header
        id: sessionRuleId5,
        priority: 1,
        action: {
            type: 'modifyHeaders',
            requestHeaders: [
                {
                    header: 'cookie',
                    operation: 'set',
                    value: `${token}`
                }
            ]
        },
        condition: {
            regexFilter: `^https:\\/\\/${hostId}\\.identity\\.oraclecloud\\.com\\/fed\\/v1\\/sp\\/sso.*$`,
            resourceTypes: resourceTypes
        }
    };

    const logoutSessionRule = {     // rule to add header
        id: logoutSessionRuleId,
        priority: 1,
        action: {
            type: 'modifyHeaders',
            requestHeaders: [
                {
                    header: 'cookie',
                    operation: 'set',
                    value: `${token}`
                }
            ]
        },
        condition: {
            regexFilter: `^https:\\/\\/${hostId}\\.identity\\.oraclecloud\\.com\\/oauth2\\/v1\\/userlogout.*$`,
            resourceTypes: resourceTypes
        }
    };

    const addRedirectSessionRuleForSafari = {     // created due to addCookieHeaderRule4 getting added to redirect calls also in safari
        id: safariRedirectSessionRuleId,
        priority: 2,
        action: {
            type: 'modifyHeaders',
            requestHeaders: [
                {
                    header: 'cookie',
                    operation: 'remove'
                }
            ]
        },
        condition: {
            urlFilter:`https://${hostId}.identity.oraclecloud.com/sso/v1/user/login`,
            resourceTypes: resourceTypes
        }
       };

    const rulesArray = [addCookieHeaderRule1, addCookieHeaderRule2, addCookieHeaderRule3, addCookieHeaderRule4, addCookieHeaderRule5, logoutSessionRule];
    if(BrowserType.SAFARI === BROWSER)
        rulesArray.push(addRedirectSessionRuleForSafari);

    browserAPI.declarativeNetRequest.updateDynamicRules({
        removeRuleIds: [sessionRuleId1, sessionRuleId2, sessionRuleId3, sessionRuleId4, sessionRuleId5, safariRedirectSessionRuleId, logoutSessionRuleId], // Remove existing rule with ID 1 if it exists
        addRules: rulesArray
    }, () => {
        if (browserAPI.runtime.lastError) {
            logger.infoHelper(helperLogTypes.ERROR,"Error updating session cookie rules: ", browserAPI.runtime.lastError);
        } else {
             logger.infoHelper(helperLogTypes.INFO,"✅ Header rule updated successfully for session cookie");
        }
    });
}

// Function to remove DNR header rules
export function removeSessionRules() {
    browserAPI.declarativeNetRequest.updateDynamicRules({
        removeRuleIds: [sessionRuleId1, sessionRuleId2, sessionRuleId3, sessionRuleId4, sessionRuleId5, safariRedirectSessionRuleId, logoutSessionRuleId] // Remove the existing rule
    }, () => {
        if (browserAPI.runtime.lastError) {
            logger.infoHelper(helperLogTypes.ERROR,"Error removing session cookie DNR rules: ", browserAPI.runtime.lastError);
        } else {
             logger.infoHelper(helperLogTypes.INFO,"❎ Session cookie DNR header rule removed.");
        }
    });
}


// separate method to update header rule for received agant values and pass to api call
const headerRuleId1 = 11;
const headerRuleId2 = 22;
const headerRuleId3 = 33;
const headerRuleId4 = 44;
const headerRuleId5 = 55;
const safariRedirectHeaderRuleId = 66;
const extBrowserRemoveCookieRuleId = 77; // this rule should always exist with Authorization header rule.

// Function to update header rules dynamically
export function updateHeaderRules(authorization, xDate) {
    const addHeaderRule1 = {     // rule to add header
        id: headerRuleId1,
        priority: 1,
        action: {
            type: 'modifyHeaders',
            requestHeaders: [
                {
                    header: customisedHeader.authorization,            // create constant for name
                    operation: 'set',
                    value: `${authorization}`
                },
                {
                    header: customisedHeader.xDate,
                    operation: 'set',
                    value: `${xDate}`
                }
            ]
        },
        condition: {
            regexFilter: `^https:\\/\\/${hostId}\\.identity\\.oraclecloud\\.com\\/oauth2\\/v1\\/authorize.*$`,
            resourceTypes: resourceTypes
        }
    };

    const addHeaderRule2 = {     // rule to add header
        id: headerRuleId2,
        priority: 1,
        action: {
            type: 'modifyHeaders',
            requestHeaders: [
                {
                    header: customisedHeader.authorization,
                    operation: 'set',
                    value: `${authorization}`
                },
                {
                    header: customisedHeader.xDate,
                    operation: 'set',
                    value: `${xDate}`
                }
            ]
        },
        condition: {
            regexFilter: `^https:\\/\\/${hostId}\\.identity\\.oraclecloud\\.com\\/fed\\/v1\\/idp\\/initiatesso.*$`,
            resourceTypes: resourceTypes
        }
    };

    const addHeaderRule3 = {     // rule to add header
        id: headerRuleId3,
        priority: 1,
        action: {
            type: 'modifyHeaders',
            requestHeaders: [
                {
                    header: customisedHeader.authorization,
                    operation: 'set',
                    value: `${authorization}`
                },
                {
                    header: customisedHeader.xDate,
                    operation: 'set',
                    value: `${xDate}`
                }
            ]
        },
        condition: {
            regexFilter: `^https:\\/\\/${hostId}\\.identity\\.oraclecloud\\.com\\/fed\\/v1\\/sp\\/initiatesso.*$`,
            resourceTypes: resourceTypes
        }
    };

    const addHeaderRule4 = {     // rule to add header
        id: headerRuleId4,
        priority: 1,
        action: {
            type: 'modifyHeaders',
            requestHeaders: [
                {
                    header: customisedHeader.authorization,
                    operation: 'set',
                    value: `${authorization}`
                },
                {
                    header: customisedHeader.xDate,
                    operation: 'set',
                    value: `${xDate}`
                }
            ]
        },
        condition: {
            regexFilter: `^https:\\/\\/${hostId}\\.identity\\.oraclecloud\\.com\\/fed\\/v1\\/idp\\/sso.*$`,
            resourceTypes: resourceTypes
        }
    };

    const addHeaderRule5 = {     // rule to add header
        id: headerRuleId5,
        priority: 1,
        action: {
            type: 'modifyHeaders',
            requestHeaders: [
                {
                    header: customisedHeader.authorization,
                    operation: 'set',
                    value: `${authorization}`
                },
                {
                    header: customisedHeader.xDate,
                    operation: 'set',
                    value: `${xDate}`
                }
            ]
        },
        condition: {
            regexFilter: `^https:\\/\\/${hostId}\\.identity\\.oraclecloud\\.com\\/fed\\/v1\\/sp\\/sso.*$`,
            resourceTypes: resourceTypes
        }
    };

    const addRedirectHeaderRuleForSafari = {     // created due to addHeaderRule4 getting added to redirect calls also in safari
        id: safariRedirectHeaderRuleId,
        priority: 2,
        action: {
            type: 'modifyHeaders',
            requestHeaders: [
                {
                    header: customisedHeader.authorization,
                    operation: 'remove',
                },
                {
                    header: customisedHeader.xDate,
                    operation: 'remove',
                }
            ]
        },
        condition: {
            urlFilter:`https://${hostId}.identity.oraclecloud.com/sso/v1/user/login`,
            resourceTypes: resourceTypes
        }
       };
    
    const removeCookieRuleExtBrowser = {     // rule to remove Cookie header for app initiated /authorize call for external browser login flow
        id: extBrowserRemoveCookieRuleId,
        priority: 2, //high priority than add cookie rule
        action: {
            type: 'modifyHeaders',
            requestHeaders: [
                {
                    header: 'cookie',
                    operation: 'remove',
                }
            ]
        },
        condition: {
            regexFilter: `^https:\\/\\/${hostId}\\.identity\\.oraclecloud\\.com\\/oauth2\\/v1\\/authorize.*client_id=OULAppId.*$`,
            resourceTypes: resourceTypes
        }
    };

    const rulesArray = [addHeaderRule1, addHeaderRule2, addHeaderRule3, addHeaderRule4, addHeaderRule5, removeCookieRuleExtBrowser];
    if(BrowserType.SAFARI === BROWSER)
        rulesArray.push(addRedirectHeaderRuleForSafari);

    browserAPI.declarativeNetRequest.updateDynamicRules({
        removeRuleIds: [headerRuleId1, headerRuleId2, headerRuleId3, headerRuleId4, headerRuleId5, safariRedirectHeaderRuleId, extBrowserRemoveCookieRuleId],
        addRules: rulesArray
    }, () => {
        if (browserAPI.runtime.lastError) {
            logger.infoHelper(helperLogTypes.ERROR, "Error updating auth DNR rules: ", browserAPI.runtime.lastError);
        } else {
            logger.infoHelper(helperLogTypes.INFO,"✅ Auth header DNR rule updated successfully");
        }
    });
}

// Function to remove DNR header rules for received agant values and pass to api call 
export function removeHeaderRules() {
    browserAPI.declarativeNetRequest.updateDynamicRules({
        removeRuleIds: [headerRuleId1, headerRuleId2, headerRuleId3, headerRuleId4, headerRuleId5, safariRedirectHeaderRuleId, extBrowserRemoveCookieRuleId] // Remove the existing rule
    }, () => {
        if (browserAPI.runtime.lastError) {
            logger.infoHelper(helperLogTypes.ERROR,"Error removing Auth DNR rules: ", browserAPI.runtime.lastError);
        } else {
             logger.infoHelper(helperLogTypes.INFO,"❎ Auth DNR header rule removed");
        }
    });
}

const queryParamRuleId1 = 111;
const queryParamRuleId2 = 222;

// Function to add queryParam rules in the signOn idcs calls
export function addQueryParamRules() {

    if(BrowserType.SAFARI === BROWSER) {
        const safariVersion = getSafariVersion();

        // If Safari version is 26.0.x , skip (https://jira.oci.oraclecorp.com/browse/EMP-12205), this redirect DNR issue will be fixed in 26.1 safari release
        if (safariVersion && safariVersion == 26) {
            logger.infoHelper(helperLogTypes.WARNING,`Safari ${safariVersion} detected — skipping add Query Param Rules.`);
            return;
        }
    }

    // constants based on environment type
    const SignIn_Ext_URL_Regex = env === "prod"
    ? "^https://signon\\.oracle\\.com/signin$"
    : "^https://signon-stage\\.oracle\\.com/signin$";

    const SignIn_Int_URL_Regex = env === "prod"
    ? "^https://signon-int\\.oracle\\.com/signin$"
    : "^https://signon-int-stage\\.oracle\\.com/signin$";

    const addQueryParamRule1 = {
        id: queryParamRuleId1,
        priority: 1,
        action: {
            type: "redirect",
            redirect: {
              // transform: {
              //   queryTransform: {
              //     addOrReplaceParams: [{ key: "emp-banner", value: true }]
              //   }
              // }
              /* Above transform object can to used to retain any existing queryParam in the signon url on redirect (doesn't work in Safari currently)*/
              url: `https://${signInExtURL}?emp-banner=true`
            }
          },
          condition: {
            regexFilter: SignIn_Ext_URL_Regex, // This url filter is of idcs login page to enter emailId
            resourceTypes: ['main_frame'], // as this is an HTML page itself
          },
    };

    const addQueryParamRule2 = {     
        id: queryParamRuleId2,
        priority: 1,
        action: {
            type: "redirect",
            redirect: {
              url: `https://${signInURL}?emp-banner=true`
            }
          },
          condition: {
            regexFilter: SignIn_Int_URL_Regex, // This url filter is of idcs login page to enter emailId
            resourceTypes: ['main_frame'], // this is an HTML page itself
          },
    };

    browserAPI.declarativeNetRequest.updateDynamicRules({
        removeRuleIds: [queryParamRuleId1, queryParamRuleId2],
        addRules: [addQueryParamRule1, addQueryParamRule2]
    }, () => {
        if (browserAPI.runtime.lastError) {
            logger.infoHelper(helperLogTypes.ERROR,"Error updating queryParam DNR rules: ",browserAPI.runtime.lastError);
        } else {
             logger.infoHelper(helperLogTypes.INFO,"✅ queryParam rule updated successfully");
        }
    });
}

// Function to remove queryParam rules from the signOn idcs calls
export function removeQueryParamRules() {
    browserAPI.declarativeNetRequest.updateDynamicRules({
        removeRuleIds: [queryParamRuleId1, queryParamRuleId2],
    }, () => {
        if (browserAPI.runtime.lastError) {
            logger.infoHelper(helperLogTypes.ERROR,"Error removing QueryParam DNR rules: ", browserAPI.runtime.lastError);
        } else {
              logger.infoHelper(helperLogTypes.INFO,"❎ DNR header rule removed for adding query params");
        }
    });
}
// Function to remove all the rules
export function removeAllRules(){
    removeSessionRules();
    removeHeaderRules();
}