
using AngleSharp;
using AngleSharp.Dom;
using Microsoft.Extensions.Logging;

namespace TestTask.Infrastructure.Services;

public enum ImpressumSearchStatus
{
    Found,
    NotFound,
    Error
}

public sealed record ImpressumSearchResult(
    ImpressumSearchStatus Status,
    string? Url = null);

public class ImpressumFinderService
{
    private readonly HttpClient _httpClient;
    private readonly ILogger<ImpressumFinderService> _logger;

    private static readonly string[] ImpressumKeywords =
    [
        "impressum",
        "imprint",
        "legal notice",
        "legal disclosure",
        "anbieterkennzeichnung"
    ];

    public ImpressumFinderService(
        HttpClient httpClient,
        ILogger<ImpressumFinderService> logger)
    {
        _httpClient = httpClient;
        _logger = logger;
    }

    public async Task<ImpressumSearchResult> FindAsync(
        string? website,
        CancellationToken cancellationToken = default)
    {
        if (string.IsNullOrWhiteSpace(website))
        {
            return new ImpressumSearchResult(
                ImpressumSearchStatus.Error);
        }

        if (!Uri.TryCreate(
                website,
                UriKind.Absolute,
                out var websiteUri) ||
            (websiteUri.Scheme != Uri.UriSchemeHttp &&
             websiteUri.Scheme != Uri.UriSchemeHttps))
        {
            _logger.LogWarning(
                "Invalid website URL: {Website}",
                website);

            return new ImpressumSearchResult(
                ImpressumSearchStatus.Error);
        }

        try
        {
            using var response = await _httpClient.GetAsync(
                websiteUri,
                HttpCompletionOption.ResponseHeadersRead,
                cancellationToken);

            response.EnsureSuccessStatusCode();

            var html = await response.Content.ReadAsStringAsync(
                cancellationToken);

            var context = BrowsingContext.New(
                Configuration.Default);

            using var document = await context.OpenAsync(
                request => request.Content(html),
                cancellationToken);

            var links = document.QuerySelectorAll("a[href]");

            foreach (var link in links)
            {
                var href = link.GetAttribute("href");

                if (string.IsNullOrWhiteSpace(href))
                {
                    continue;
                }

                var text = link.TextContent.Trim();

                var combined =
                    $"{text} {href}".ToLowerInvariant();

                if (!ImpressumKeywords.Any(
                        keyword => combined.Contains(keyword)))
                {
                    continue;
                }

                if (!Uri.TryCreate(
                        websiteUri,
                        href,
                        out var impressumUri))
                {
                    continue;
                }

                if (impressumUri.Scheme != Uri.UriSchemeHttp &&
                    impressumUri.Scheme != Uri.UriSchemeHttps)
                {
                    continue;
                }

                _logger.LogInformation(
                    "Impressum found: {Url}",
                    impressumUri);

                return new ImpressumSearchResult(
                    ImpressumSearchStatus.Found,
                    impressumUri.ToString());
            }

            _logger.LogInformation(
                "Impressum link not found on {Website}",
                website);

            return new ImpressumSearchResult(
                ImpressumSearchStatus.NotFound);
        }
        catch (OperationCanceledException)
            when (cancellationToken.IsCancellationRequested)
        {
            throw;
        }
        catch (Exception ex)
        {
            _logger.LogError(
                ex,
                "Failed to search Impressum on {Website}",
                website);

            return new ImpressumSearchResult(
                ImpressumSearchStatus.Error);
        }
    }
}
