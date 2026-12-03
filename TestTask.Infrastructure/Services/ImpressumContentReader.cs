
using System.Text;
using System.Text.RegularExpressions;
using AngleSharp;
using AngleSharp.Dom;
using Microsoft.Extensions.Logging;

namespace TestTask.Infrastructure.Services;

public class ImpressumContentReader
{
    private readonly HttpClient _httpClient;
    private readonly ILogger<ImpressumContentReader> _logger;

    private static readonly HashSet<string> NonContentElements =
        new(StringComparer.OrdinalIgnoreCase)
        {
            "script",
            "style",
            "noscript",
            "svg",
            "iframe",
            "template"
        };

    private static readonly HashSet<string> IrrelevantElements =
        new(StringComparer.OrdinalIgnoreCase)
        {
            "nav",
            "button",
            "input",
            "select",
            "textarea",
            "form"
        };

    private static readonly HashSet<string> BlockElements =
        new(StringComparer.OrdinalIgnoreCase)
        {
            "address",
            "article",
            "blockquote",
            "div",
            "dl",
            "dt",
            "dd",
            "fieldset",
            "figcaption",
            "figure",
            "h1",
            "h2",
            "h3",
            "h4",
            "h5",
            "h6",
            "li",
            "main",
            "ol",
            "p",
            "section",
            "table",
            "tr",
            "ul"
        };

    private static readonly string[] IrrelevantKeywords =
    [
        "cookie-banner",
        "cookie-notice",
        "cookie-consent",
        "consent-banner",
        "newsletter",
        "subscribe",
        "social-share",
        "share-buttons",
        "social-media",
        "breadcrumb",
        "search-form",
        "search-box",
        "language-switcher",
        "shopping-cart",
        "cart-widget",
        "popup",
        "modal",
        "advertisement",
        "advertising"
    ];

    private static readonly string[] LegalKeywords =
    [
        "impressum",
        "imprint",
        "anbieterkennzeichnung",
        "angaben gemäß",
        "angaben gemaess",
        "geschäftsführer",
        "geschaeftsfuehrer",
        "vertretungsberechtigt",
        "verantwortlich",
        "registergericht",
        "handelsregister",
        "registernummer",
        "umsatzsteuer",
        "ust-id",
        "vat",
        "steuer",
        "anschrift",
        "adresse",
        "address",
        "telefon",
        "phone",
        "e-mail",
        "email",
        "kontakt",
        "contact",
        "haftung",
        "haftungsausschluss",
        "berufsrecht",
        "aufsichtsbehörde",
        "aufsichtsbehoerde",
        "rechtsform",
        "sitz der gesellschaft",
        "postanschrift"
    ];

    private static readonly string[] IrrelevantLinePatterns =
    [
        @"^accept all cookies$",
        @"^reject all cookies$",
        @"^accept cookies$",
        @"^cookie settings$",
        @"^manage cookies$",
        @"^we use cookies.*$",
        @"^this website uses cookies.*$",
        @"^diese website verwendet cookies.*$",
        @"^wir verwenden cookies.*$",
        @"^alle cookies akzeptieren$",
        @"^nur notwendige cookies.*$",
        @"^einstellungen speichern$",
        @"^subscribe to our newsletter$",
        @"^sign up for our newsletter$",
        @"^newsletter abonnieren$",
        @"^search$",
        @"^suche$",
        @"^menu$",
        @"^menü$",
        @"^home$",
        @"^startseite$",
        @"^zurück nach oben$",
        @"^back to top$"
    ];

    public ImpressumContentReader(
        HttpClient httpClient,
        ILogger<ImpressumContentReader> logger)
    {
        _httpClient = httpClient;
        _logger = logger;
    }

    public async Task<string?> ReadAsync(
        string? impressumUrl,
        CancellationToken cancellationToken = default)
    {
        if (string.IsNullOrWhiteSpace(impressumUrl))
        {
            return null;
        }

        if (!Uri.TryCreate(impressumUrl, UriKind.Absolute, out var uri) ||
            (uri.Scheme != Uri.UriSchemeHttp &&
             uri.Scheme != Uri.UriSchemeHttps))
        {
            _logger.LogWarning(
                "Invalid Impressum URL: {Url}",
                impressumUrl);

            return null;
        }

        try
        {
            using var response = await _httpClient.GetAsync(
                uri,
                HttpCompletionOption.ResponseHeadersRead,
                cancellationToken);

            response.EnsureSuccessStatusCode();

            var html = await response.Content.ReadAsStringAsync(
                cancellationToken);

            var context = BrowsingContext.New(Configuration.Default);

            using var document = await context.OpenAsync(
                request => request.Content(html),
                cancellationToken);

            if (document.Body is null)
            {
                _logger.LogWarning(
                    "HTML document has no body: {Url}",
                    impressumUrl);

                return null;
            }

            var originalElementCount =
                document.Body.QuerySelectorAll("*").Length;

            var originalText = ExtractAndNormalizeText(
                document.Body,
                includeIrrelevantElements: true);

            RemoveIrrelevantElements(document);

            var remainingElementCount =
                document.Body.QuerySelectorAll("*").Length;

            var extractedText = ExtractAndNormalizeText(
                document.Body,
                includeIrrelevantElements: false);

            if (string.IsNullOrWhiteSpace(extractedText))
            {
                _logger.LogWarning(
                    "No readable content found at {Url}",
                    impressumUrl);

                return null;
            }

            var optimizedText = OptimizeLegalText(extractedText);

            if (string.IsNullOrWhiteSpace(optimizedText))
            {
                _logger.LogWarning(
                    "Optimization produced empty content at {Url}",
                    impressumUrl);

                return null;
            }

            var removedElements =
                originalElementCount - remainingElementCount;

            var removedCharacters = Math.Max(
                0,
                originalText.Length - optimizedText.Length);

            _logger.LogInformation(
                "Impressum HTML filtering for {Url}: elements before {Before}, after {After}, removed {Removed}.",
                impressumUrl,
                originalElementCount,
                remainingElementCount,
                removedElements);

            _logger.LogInformation(
                "Impressum optimization for {Url}: characters before filtering {BeforeFiltering}, after HTML filtering {AfterFiltering}, after text optimization {AfterOptimization}, total saved {Saved} ({Percentage:F1}%). Estimated tokens before {TokensBefore}, after {TokensAfter}.",
                impressumUrl,
                originalText.Length,
                extractedText.Length,
                optimizedText.Length,
                removedCharacters,
                CalculateReductionPercentage(
                    originalText.Length,
                    optimizedText.Length),
                EstimateTokens(originalText),
                EstimateTokens(optimizedText));

            return optimizedText;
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
                "Failed to read Impressum content from {Url}",
                impressumUrl);

            return null;
        }
    }

    private static void RemoveIrrelevantElements(IDocument document)
    {
        var elements = document.QuerySelectorAll("*").ToArray();

        foreach (var element in elements)
        {
            if (element.Parent is null)
            {
                continue;
            }

            if (NonContentElements.Contains(element.LocalName) ||
                IrrelevantElements.Contains(element.LocalName) ||
                element.HasAttribute("hidden") ||
                string.Equals(
                    element.GetAttribute("aria-hidden"),
                    "true",
                    StringComparison.OrdinalIgnoreCase) ||
                IsIrrelevantElement(element))
            {
                element.Parent.RemoveChild(element);
            }
        }
    }

    private static bool IsIrrelevantElement(IElement element)
    {
        var role = element.GetAttribute("role");

        if (string.Equals(
                role,
                "navigation",
                StringComparison.OrdinalIgnoreCase) ||
            string.Equals(
                role,
                "search",
                StringComparison.OrdinalIgnoreCase))
        {
            return !ContainsLegalInformation(element.TextContent);
        }

        var attributes = string.Join(
            " ",
            element.GetAttribute("id"),
            element.GetAttribute("class"),
            element.GetAttribute("aria-label"));

        if (!IrrelevantKeywords.Any(keyword =>
                attributes.Contains(
                    keyword,
                    StringComparison.OrdinalIgnoreCase)))
        {
            return false;
        }

        return !ContainsLegalInformation(element.TextContent);
    }

    private static string ExtractAndNormalizeText(
        INode node,
        bool includeIrrelevantElements)
    {
        var builder = new StringBuilder();

        ExtractText(
            node,
            builder,
            includeIrrelevantElements);

        return NormalizeText(builder.ToString());
    }

    private static void ExtractText(
        INode node,
        StringBuilder builder,
        bool includeIrrelevantElements)
    {
        if (node is IText text)
        {
            builder.Append(text.Data);
            builder.Append(' ');
            return;
        }

        if (node is not IElement element)
        {
            foreach (var child in node.ChildNodes)
            {
                ExtractText(
                    child,
                    builder,
                    includeIrrelevantElements);
            }

            return;
        }

        var tagName = element.LocalName;

        if (NonContentElements.Contains(tagName) ||
            (!includeIrrelevantElements &&
             IrrelevantElements.Contains(tagName)))
        {
            return;
        }

        if (tagName.Equals(
                "br",
                StringComparison.OrdinalIgnoreCase))
        {
            builder.AppendLine();
            return;
        }

        var isBlock = BlockElements.Contains(tagName);

        if (isBlock)
        {
            builder.AppendLine();
        }

        foreach (var child in element.ChildNodes)
        {
            ExtractText(
                child,
                builder,
                includeIrrelevantElements);
        }

        if (isBlock)
        {
            builder.AppendLine();
        }
    }

    private static string NormalizeText(string text)
    {
        var lines = text
            .Split(
                ['\r', '\n'],
                StringSplitOptions.RemoveEmptyEntries)
            .Select(NormalizeInlineText)
            .Where(line => line.Length > 0);

        return string.Join(
            Environment.NewLine,
            lines);
    }

    private static string NormalizeInlineText(string text)
    {
        return Regex.Replace(text, @"\s+", " ").Trim();
    }

    private static string OptimizeLegalText(string text)
    {
        var lines = text.Split(
            Environment.NewLine,
            StringSplitOptions.RemoveEmptyEntries);

        var optimizedLines = new List<string>();

        var seenLines = new HashSet<string>(
            StringComparer.OrdinalIgnoreCase);

        foreach (var line in lines)
        {
            var normalizedLine = NormalizeInlineText(line);

            if (normalizedLine.Length == 0)
            {
                continue;
            }

            if (IsIrrelevantLine(normalizedLine) &&
                !ContainsLegalInformation(normalizedLine))
            {
                continue;
            }

            if (!seenLines.Add(normalizedLine))
            {
                continue;
            }

            optimizedLines.Add(normalizedLine);
        }

        return string.Join(
            Environment.NewLine,
            optimizedLines);
    }

    private static bool IsIrrelevantLine(string line)
    {
        return IrrelevantLinePatterns.Any(pattern =>
            Regex.IsMatch(
                line,
                pattern,
                RegexOptions.IgnoreCase |
                RegexOptions.CultureInvariant));
    }

    private static bool ContainsLegalInformation(string text)
    {
        return LegalKeywords.Any(keyword =>
            text.Contains(
                keyword,
                StringComparison.OrdinalIgnoreCase));
    }

    private static int EstimateTokens(string text)
    {
        return (int)Math.Ceiling(text.Length / 4.0);
    }

    private static double CalculateReductionPercentage(
        int originalLength,
        int optimizedLength)
    {
        if (originalLength == 0)
        {
            return 0;
        }

        return Math.Max(
            0,
            originalLength - optimizedLength) * 100.0 /
            originalLength;
    }
}
