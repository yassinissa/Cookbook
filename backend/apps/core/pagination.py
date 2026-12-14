from rest_framework.pagination import PageNumberPagination


class AppPagination(PageNumberPagination):
    """25 rows by default; a screen that searches / filters in the browser
    needs the whole list and may ask for bigger pages with `?page_size=`."""
    page_size_query_param = 'page_size'
    max_page_size = 1000
