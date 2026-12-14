# Troubleshooting Guide

## Google Cloud API Permission Errors

### Error: "Lightning dunning decision is deny" or "PERMISSION_DENIED"

This error indicates that your Google Cloud project does not have the proper billing or API permissions configured for the Gemini API.

---

## Quick Fix: Enable Mock Mode

If you want to test the application without fixing the API permissions immediately:

1. Open the `.env` file
2. Change `MOCK_MODE=false` to `MOCK_MODE=true`
3. Restart the backend server

```env
MOCK_MODE=true
```

In mock mode, the application will simulate API responses with sample data, allowing you to test the UI and file processing workflow without making actual API calls.

---

## Proper Fix: Enable Google Cloud Billing & API

### Step 1: Enable Billing for Your Project

1. Go to the [Google Cloud Console Billing page](https://console.cloud.google.com/billing)
2. Sign in with your Google account
3. Click "Link a billing account" or create a new billing account
4. Select your project and link it to the billing account
5. Ensure your billing account has a valid payment method

### Step 2: Enable the Gemini API

1. Go to the [Google Cloud API Library](https://console.cloud.google.com/apis/library/aiplatform.googleapis.com)
2. Make sure the correct project is selected (check the project dropdown at the top)
3. Click "Enable" to enable the Vertex AI API (which includes Gemini)

Alternatively, you can enable it via the command line:

```bash
gcloud services enable aiplatform.googleapis.com --project=YOUR_PROJECT_ID
```

### Step 3: Verify API Key Permissions

1. Go to [Google Cloud Credentials](https://console.cloud.google.com/apis/credentials)
2. Find your API key (the one in your `.env` file)
3. Click on the API key to edit it
4. Under "API restrictions", ensure "Vertex AI API" is selected
5. Save the changes

### Step 4: Check Quotas and Limits

1. Go to [Google Cloud Quotas](https://console.cloud.google.com/iam-admin/quotas)
2. Search for "Vertex AI" or "Gemini"
3. Ensure you haven't exceeded any quota limits

---

## Testing Your Configuration

After completing the setup:

1. Set `MOCK_MODE=false` in your `.env` file
2. Restart the backend server
3. Try processing an image or PDF file
4. Check the logs for success messages

---

## Common Issues and Solutions

### Issue: "API key not valid"

**Solution:** Generate a new API key in the Google Cloud Console and update your `.env` file.

### Issue: "Project not found"

**Solution:** Ensure the project ID in your API key matches the project where you enabled billing and the API.

### Issue: "Quota exceeded"

**Solution:** You may need to request a quota increase or wait for the quota to reset.

### Issue: "Billing account not found"

**Solution:** Create a billing account and link it to your project.

---

## Still Having Issues?

1. Check the [Google Cloud Status Dashboard](https://status.cloud.google.com/) for any ongoing outages
2. Review the [Gemini API Documentation](https://ai.google.dev/gemini-api/docs)
3. Contact Google Cloud Support for billing-related issues

---

## Development Mode

For local development without API access, mock mode is recommended. This allows you to:

- Test the file upload workflow
- Verify the UI components
- Develop frontend features
- Test Excel/CSV processing (which doesn't require the API)

Remember to disable mock mode when deploying to production or when you need actual AI extraction.
