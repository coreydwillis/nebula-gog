using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;

namespace Nebula;

internal static class DownloadTransport
{
    internal static async Task<(HttpResponseMessage Response, long Offset)> OpenAsync(
        HttpClient client, string url, string authorization, long offset, CancellationToken cancellationToken)
    {
        async Task<HttpResponseMessage> SendAsync(long start)
        {
            using var request = new HttpRequestMessage(HttpMethod.Get, url);
            if (!string.IsNullOrEmpty(authorization))
                request.Headers.TryAddWithoutValidation("Authorization", authorization);
            if (start > 0)
                request.Headers.Range = new RangeHeaderValue(start, null);
            return await client.SendAsync(request, HttpCompletionOption.ResponseHeadersRead, cancellationToken);
        }

        var response = await SendAsync(offset);
        if (offset > 0 && response.StatusCode == HttpStatusCode.RequestedRangeNotSatisfiable)
        {
            response.Dispose();
            // The server no longer accepts the partial file. Only truncate it
            // after a successful full response has been received.
            response = await SendAsync(0);
            offset = 0;
        }
        return (response, offset);
    }
}
